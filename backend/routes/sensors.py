from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from auth.device_keys import authenticate_device, issue_device_key
from auth.permissions import require_auth, require_permission
from database.connection import get_db
from models.flood_data import FloodData, Prediction
from models.sensor import READING_FIELD_FOR_TYPE, Sensor
from schemas.data_schema import SensorCreate, SensorDataCreate
from services.prediction import record_live_prediction
from services.readings import READING_FIELDS, sensor_health, sensor_status
from services.sms_alerts import send_flood_sms_alerts
from utils.config import settings
from utils.serializers import model_to_dict
from utils.timeutil import as_utc, iso, utc_now

router = APIRouter(prefix="/sensors", tags=["Sensors & IoT"])


def serialize_sensor(sensor: Sensor, db: Optional[Session] = None) -> dict:
    """Sensor row with `status` computed from last_seen (never trusted from the stored value)."""
    data = model_to_dict(sensor)
    data["status"] = sensor_status(sensor)
    if db is not None:
        if (data.get("latitude") is None or data.get("longitude") is None):
            latest_geo = (db.query(FloodData)
                          .filter(FloodData.sensor_id == sensor.id,
                                  FloodData.latitude.isnot(None),
                                  FloodData.longitude.isnot(None))
                          .order_by(desc(FloodData.recorded_at)).first())
            if latest_geo:
                data["latitude"] = latest_geo.latitude
                data["longitude"] = latest_geo.longitude

        latest_reading = (db.query(FloodData)
                          .filter(FloodData.sensor_id == sensor.id)
                          .order_by(desc(FloodData.recorded_at)).first())
        if latest_reading:
            data["water_level"] = latest_reading.water_level
            data["rainfall"] = latest_reading.rainfall
            data["reading_recorded_at"] = iso(latest_reading.recorded_at)
            age = utc_now() - as_utc(latest_reading.recorded_at)
            data["is_stale"] = age > timedelta(minutes=settings.LIVE_READING_WINDOW_MINUTES)
            data["is_offline"] = age > timedelta(minutes=settings.SENSOR_OFFLINE_AFTER_MINUTES)
            if not data.get("last_seen") and latest_reading.recorded_at:
                data["last_seen"] = iso(latest_reading.recorded_at)
        else:
            data["water_level"] = None
            data["rainfall"] = None
            data["reading_recorded_at"] = None
            data["is_stale"] = True
            data["is_offline"] = True

        latest_pred = (db.query(Prediction)
                       .filter(Prediction.sensor_id == sensor.id)
                       .order_by(desc(Prediction.predicted_at)).first())
        if latest_pred:
            data["risk_level"] = latest_pred.risk_level
            data["confidence"] = latest_pred.confidence
            data["predicted_at"] = iso(latest_pred.predicted_at)
        else:
            data["risk_level"] = None
            data["confidence"] = None
            data["predicted_at"] = None
    return data


@router.get("/live")
async def get_live_reading(sensor_id: Optional[str] = None, db: Session = Depends(get_db)):
    """
    Latest reading from the most-recently-active sensor (or a specific sensor_id).
    No authentication required — safe for the public dashboard panel.
    Returns null fields when no data has been received yet.
    """
    query = db.query(FloodData)
    if sensor_id:
        sensor = db.query(Sensor).filter(Sensor.sensor_id == sensor_id).first()
        if sensor:
            query = query.filter(FloodData.sensor_id == sensor.id)
    row = query.order_by(desc(FloodData.recorded_at)).first()

    if row is None:
        return {
            "sensor_id": sensor_id,
            "water_level": None,
            "rainfall": None,
            "temperature": None,
            "humidity": None,
            "river_flow": None,
            "latitude": None,
            "longitude": None,
            "recorded_at": None,
            "risk_level": None,
            "online": False,
        }

    # Resolve the sensor that owns this reading
    owner = db.query(Sensor).filter(Sensor.id == row.sensor_id).first()
    # Determine online status: online if reading arrived within SENSOR_OFFLINE_AFTER_MINUTES
    is_online = False
    if row.recorded_at:
        age = utc_now() - as_utc(row.recorded_at)
        is_online = age <= timedelta(minutes=settings.SENSOR_OFFLINE_AFTER_MINUTES)

    # Latest prediction for this sensor
    pred = (db.query(Prediction)
            .filter(Prediction.sensor_id == row.sensor_id)
            .order_by(desc(Prediction.predicted_at)).first())

    return {
        "sensor_id": owner.sensor_id if owner else None,
        "sensor_name": owner.name if owner else None,
        "water_level": row.water_level,
        "rainfall": row.rainfall,
        "temperature": row.temperature,
        "humidity": row.humidity,
        "river_flow": row.river_flow,
        "latitude": row.latitude,
        "longitude": row.longitude,
        "recorded_at": iso(row.recorded_at),
        "risk_level": pred.risk_level if pred else None,
        "online": is_online,
    }


@router.get("/")
async def get_all_sensors(current_user=Depends(require_auth), db: Session = Depends(get_db)):
    sensors = db.query(Sensor).filter(Sensor.is_active.is_(True)).order_by(Sensor.id).all()
    return [serialize_sensor(s, db=db) for s in sensors]


@router.get("/dashboard")
async def get_sensor_dashboard(current_user=Depends(require_auth), db: Session = Depends(get_db)):
    """Sensor health summary plus every active sensor."""
    sensors = db.query(Sensor).filter(Sensor.is_active.is_(True)).order_by(Sensor.id).all()
    return {**sensor_health(db), "sensors": [serialize_sensor(s, db=db) for s in sensors]}


@router.post("/data")
async def ingest_sensor_data(
    data: SensorDataCreate,
    sensor: Sensor = Depends(authenticate_device),
    db: Session = Depends(get_db),
):
    """
    IoT endpoint to receive sensor data. Requires the device's `X-Device-Key`
    header; the key must belong to the `sensor_id` in the body. Sensors must be
    registered (and given a key) first — unknown devices are not auto-created.
    Each reading also produces a live flood-risk prediction.
    """
    if data.sensor_id != sensor.sensor_id:
        raise HTTPException(status_code=401, detail="Device key does not match sensor_id")
    if not sensor.is_active:
        raise HTTPException(status_code=403, detail="Sensor is deactivated")

    readings = data.model_dump(include=set(READING_FIELDS))
    own_field = READING_FIELD_FOR_TYPE.get(sensor.type)
    if own_field and readings.get(own_field) is not None:
        sensor.current_value = readings[own_field]
    if data.battery_level is not None:
        sensor.battery_level = data.battery_level
    if data.latitude is not None and data.longitude is not None:
        sensor.latitude = data.latitude
        sensor.longitude = data.longitude
    sensor.last_seen = utc_now()

    db.add(FloodData(sensor_id=sensor.id, latitude=data.latitude, longitude=data.longitude, **readings))
    db.flush()

    # ── Dam LSTM live buffer hook ──────────────────────────────────────────────
    # Push the raw reading into the rolling window for LSTM inference.
    # This is intentionally placed AFTER db.flush() so the FloodData row exists
    # before the buffer is updated.  Any buffer error must never affect the
    # existing sensor ingestion path — hence the broad try/except with logging.
    # NOTE: water_level is in METRES (as stored in FloodData). The buffer
    # converts to centimetres internally (× 100). The 10.5 cm depth calibration
    # is NOT applied here — it will be added in a later step once the hardware
    # has been mounted and the reference height confirmed.
    try:
        from ml.dam.live_buffer import dam_buffer
        import logging as _logging
        _log = _logging.getLogger(__name__)
        dam_buffer.push(data.water_level, data.rainfall, utc_now())
        _log.debug(
            "DamBuffer push: wl=%.4f m  rain=%.1f  sensor=%s",
            data.water_level or 0.0,
            data.rainfall or 0.0,
            sensor.sensor_id,
        )
    except Exception as _exc:
        import logging as _logging
        _logging.getLogger(__name__).warning(
            "DamBuffer push failed (sensor data already saved): %s", _exc, exc_info=True
        )

    prediction = record_live_prediction(db, sensor_id=sensor.id)
    db.commit()

    # ── SMS flood alert hook ───────────────────────────────────────────────────
    # Must run AFTER db.commit() so sensor data and prediction are durably stored
    # before any SMS is dispatched.  Failures are caught and logged; they must
    # never interrupt the sensor ingestion response.
    try:
        _risk = prediction.risk_level if prediction else "safe"
        await send_flood_sms_alerts(db, _risk)
    except Exception as _sms_exc:
        import logging as _sms_logging
        _sms_logging.getLogger(__name__).error(
            "SMS alert hook error (sensor data already committed): %s", _sms_exc, exc_info=True
        )

    return {"status": "received", "sensor_id": sensor.id,
            "risk_level": prediction.risk_level if prediction else None}


@router.get("/data/history")
async def get_sensor_history(
    sensor_id: Optional[int] = None,
    hours: int = Query(24, ge=1, le=720),
    current_user=Depends(require_auth),
    db: Session = Depends(get_db)
):
    cutoff = utc_now() - timedelta(hours=hours)
    query = db.query(FloodData).filter(FloodData.recorded_at >= cutoff)
    if sensor_id:
        query = query.filter(FloodData.sensor_id == sensor_id)
    return [model_to_dict(d) for d in query.order_by(FloodData.recorded_at).all()]


@router.post("/admin/register-sensor", status_code=201)
async def register_sensor(
    data: SensorCreate,
    current_user=Depends(require_permission("sensors.manage")),
    db: Session = Depends(get_db)
):
    """Register a sensor. The response contains `device_key` once — flash it into the device."""
    existing = db.query(Sensor).filter(Sensor.sensor_id == data.sensor_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Sensor ID already registered")
    sensor = Sensor(**data.model_dump(mode="json"))
    device_key = issue_device_key(sensor)
    db.add(sensor)
    db.commit()
    db.refresh(sensor)
    return {**serialize_sensor(sensor), "device_key": device_key}


@router.post("/admin/{sensor_id}/rotate-key")
async def rotate_sensor_key(
    sensor_id: int,
    current_user=Depends(require_permission("sensors.manage")),
    db: Session = Depends(get_db)
):
    """Issue a new device key (the old one stops working immediately). Returned once."""
    sensor = db.query(Sensor).filter(Sensor.id == sensor_id).first()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor not found")
    device_key = issue_device_key(sensor)
    db.commit()
    return {"sensor_id": sensor.sensor_id, "device_key": device_key}


@router.get("/{sensor_id}")
async def get_sensor(sensor_id: int, current_user=Depends(require_auth), db: Session = Depends(get_db)):
    sensor = db.query(Sensor).filter(Sensor.id == sensor_id).first()
    if not sensor:
        raise HTTPException(status_code=404, detail="Sensor not found")
    return serialize_sensor(sensor, db=db)

