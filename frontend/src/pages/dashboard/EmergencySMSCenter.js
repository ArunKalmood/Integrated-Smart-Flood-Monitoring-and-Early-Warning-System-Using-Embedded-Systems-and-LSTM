import React, { useState, useEffect, useCallback } from 'react';
import {
  Radio, Send, ShieldAlert, XCircle, Clock,
  RefreshCw, Power, Sparkles, MessageSquare, Users, Settings,
  Smartphone, Eye, RotateCcw,
  Navigation, MapPin, Search, Building2, Crosshair, Compass, LocateFixed, CheckCircle2
} from 'lucide-react';
import { emergencySmsAPI } from '../../services/api';
import StatCard from '../../components/common/StatCard';
import EmptyState from '../../components/common/EmptyState';
import toast, { toastError } from '../../utils/toast';
import { formatDate } from '../../utils/datetime';

const SEVERITY_CONFIG = {
  LOW:      { label: 'Low Risk',      color: 'emerald', bg: 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20', defaultRadius: 1 },
  MEDIUM:   { label: 'Medium Risk',   color: 'amber',   bg: 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20',     defaultRadius: 3 },
  HIGH:     { label: 'High Risk',     color: 'orange',  bg: 'bg-orange-500/10 text-orange-600 dark:text-orange-400 border-orange-500/20',   defaultRadius: 5 },
  CRITICAL: { label: 'Critical Risk', color: 'red',     bg: 'bg-red-500/10 text-red-600 dark:text-red-400 border-red-500/20',             defaultRadius: 10 },
};

const PLACEHOLDERS = [
  { tag: '{severity}', desc: 'LOW, MEDIUM, HIGH, CRITICAL' },
  { tag: '{status}', desc: 'ACTIVE, RESOLVED' },
  { tag: '{location}', desc: 'Incident area name' },
  { tag: '{latitude}', desc: 'Latitude coordinate' },
  { tag: '{longitude}', desc: 'Longitude coordinate' },
  { tag: '{radius}', desc: 'Broadcast radius in KM' },
  { tag: '{time}', desc: 'UTC timestamp' },
  { tag: '{alert_id}', desc: 'Unique event identifier' },
];

const PRESET_ZONES = [
  { id: 'adyar-basin', name: 'Adyar River Basin', city: 'Chennai', latitude: 13.0012, longitude: 80.2565, default_radius: 4.0 },
  { id: 'velachery-lake', name: 'Velachery Lake Zone', city: 'Chennai', latitude: 12.9759, longitude: 80.2212, default_radius: 3.5 },
  { id: 'guindy-ind', name: 'Guindy Industrial Area', city: 'Chennai', latitude: 13.0067, longitude: 80.2025, default_radius: 3.0 },
  { id: 'tambaram-south', name: 'Tambaram Lowlands', city: 'Chennai', latitude: 12.9249, longitude: 80.1000, default_radius: 5.0 },
  { id: 'chembarambakkam', name: 'Chembarambakkam Dam Area', city: 'Kanchipuram', latitude: 13.0116, longitude: 80.0163, default_radius: 6.0 },
  { id: 'redhills', name: 'Red Hills Reservoir', city: 'Tiruvallur', latitude: 13.1932, longitude: 80.1788, default_radius: 5.0 },
  { id: 'bidar-floodplain', name: 'Bidar District Flood Plain', city: 'Bidar', latitude: 17.9104, longitude: 77.5199, default_radius: 8.0 },
];

export default function EmergencySMSCenter() {
  // Status & Telemetry State
  const [status, setStatus] = useState(null);
  const [refreshing, setRefreshing] = useState(false);

  // Broadcast Configuration State
  const [sendingMode, setSendingMode] = useState('manual'); // 'manual' | 'ai'
  const [severity, setSeverity] = useState('HIGH');
  const [dynamicRadius, setDynamicRadius] = useState(true);
  const [radiusKm, setRadiusKm] = useState(5.0);
  const [locationName, setLocationName] = useState('Adyar River Basin Lowlands');
  const [targetArea, setTargetArea] = useState('Adyar River Basin Lowlands');
  const [latitude, setLatitude] = useState(13.0827);
  const [longitude, setLongitude] = useState(80.2707);
  const [affectedUserId, setAffectedUserId] = useState('');

  // Location & Area Selection State
  const [availableAreas, setAvailableAreas] = useState([]);
  const [selectedAreaId, setSelectedAreaId] = useState('adyar-basin');
  const [detectingLocation, setDetectingLocation] = useState(false);
  const [areaSearchLoading, setAreaSearchLoading] = useState(false);
  const [areaSearchResults, setAreaSearchResults] = useState([]);
  const [searchDropdownOpen, setSearchDropdownOpen] = useState(false);

  // Severity Radius Config (Editable)
  const [severityRadii, setSeverityRadii] = useState({
    LOW: 1.0,
    MEDIUM: 3.0,
    HIGH: 5.0,
    CRITICAL: 10.0,
  });

  // Message & Templates State
  const [templates, setTemplates] = useState([]);
  const [selectedTemplateId, setSelectedTemplateId] = useState('');
  const [messageText, setMessageText] = useState(
    'EMERGENCY ALERT: {severity} flood risk in effect for {location}. High water levels detected within {radius} km. Stay alert and prepare to relocate. Alert ID: {alert_id}'
  );
  const [aiGenerating, setAiGenerating] = useState(false);
  const [aiReasoning, setAiReasoning] = useState('');

  // Recipients & Cost Breakdown
  const [recipientSummary, setRecipientSummary] = useState(null);
  const [calculatingRecipients, setCalculatingRecipients] = useState(false);

  // Preview & Confirmation Modal State
  const [previewData, setPreviewData] = useState(null);
  const [previewModalOpen, setPreviewModalOpen] = useState(false);
  const [criticalConfirmed, setCriticalConfirmed] = useState(false);
  const [broadcasting, setBroadcasting] = useState(false);

  // Test SMS State
  const [testPhone, setTestPhone] = useState('');
  const [testSending, setTestSending] = useState(false);

  // Provider Settings Drawer / Modal
  const [providerModalOpen, setProviderModalOpen] = useState(false);
  const [providerType, setProviderType] = useState('exotel');

  // Targeting Scope State ('LOCATION' | 'ALL' | 'AFFECTED_AREA')
  const [targetMode, setTargetMode] = useState('LOCATION');

  // Registered Users Management State
  const [registeredUsers, setRegisteredUsers] = useState([]);
  const [userMetrics, setUserMetrics] = useState({
    total_registered: 0,
    total_with_phone: 0,
    total_with_location: 0,
    cities: [],
  });
  const [userSearch, setUserSearch] = useState('');
  const [userLocationFilter, setUserLocationFilter] = useState('all');
  const [loadingUsers, setLoadingUsers] = useState(false);

  // Tabs
  const [activeTab, setActiveTab] = useState('composer'); // 'composer' | 'history' | 'audit'
  const [history, setHistory] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [retryingId, setRetryingId] = useState(null);

  // Load Status, Templates, History, and Available Areas
  const loadData = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    try {
      const [statusRes, tplRes, histRes, auditRes, areasRes] = await Promise.all([
        emergencySmsAPI.getStatus(),
        emergencySmsAPI.getTemplates(),
        emergencySmsAPI.getHistory({ limit: 30 }),
        emergencySmsAPI.getAuditLogs({ limit: 50 }),
        emergencySmsAPI.getAvailableAreas().catch(() => ({ data: { all_areas: [] } })),
      ]);
      setStatus(statusRes.data);
      if (statusRes.data?.severity_radius_configuration) {
        setSeverityRadii(statusRes.data.severity_radius_configuration);
      }
      if (statusRes.data?.provider_configuration?.provider) {
        setProviderType(statusRes.data.provider_configuration.provider);
      }
      setTemplates(tplRes.data || []);
      setHistory(histRes.data?.items || []);
      setAuditLogs(auditRes.data || []);
      if (areasRes.data?.all_areas) {
        setAvailableAreas(areasRes.data.all_areas);
      }
    } catch (err) {
      toastError(err);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Sync radius based on dynamic radius mode & severity
  useEffect(() => {
    if (dynamicRadius) {
      const defaultForSev = severityRadii[severity] || SEVERITY_CONFIG[severity]?.defaultRadius || 5.0;
      setRadiusKm(defaultForSev);
    }
  }, [severity, dynamicRadius, severityRadii]);

  // Load Registered Users for Audience Management
  const loadRegisteredUsers = useCallback(async () => {
    setLoadingUsers(true);
    try {
      const params = {};
      if (userSearch.trim()) params.search = userSearch.trim();
      if (userLocationFilter !== 'all') params.location = userLocationFilter;
      const res = await emergencySmsAPI.getRegisteredUsers(params);
      if (!res || !res.data) return;
      setRegisteredUsers(res.data?.users || []);
      setUserMetrics({
        total_registered: res.data?.total_registered ?? 0,
        total_with_phone: res.data?.total_with_phone ?? 0,
        total_with_location: res.data?.total_with_location ?? 0,
        cities: res.data?.cities || [],
      });
    } catch {
      // silently handle background errors
    } finally {
      setLoadingUsers(false);
    }
  }, [userSearch, userLocationFilter]);

  useEffect(() => {
    loadRegisteredUsers();
  }, [loadRegisteredUsers]);

  // Recalculate recipient summary whenever location, area, radius, severity, or targetMode changes
  const refreshRecipients = useCallback(async () => {
    setCalculatingRecipients(true);
    try {
      const payload = {
        latitude: parseFloat(latitude) || 13.0827,
        longitude: parseFloat(longitude) || 80.2707,
        radius_km: parseFloat(radiusKm) || 5.0,
        affected_user_id: affectedUserId ? parseInt(affectedUserId, 10) : null,
        target_area: targetArea || locationName || null,
        target_mode: targetMode,
      };
      const res = await emergencySmsAPI.calculateRecipients(payload);
      setRecipientSummary(res.data);
    } catch (err) {
      // silently handle background calculate errors
    } finally {
      setCalculatingRecipients(false);
    }
  }, [latitude, longitude, radiusKm, affectedUserId, targetArea, locationName, targetMode]);

  useEffect(() => {
    const timer = setTimeout(refreshRecipients, 400);
    return () => clearTimeout(timer);
  }, [refreshRecipients]);

  // GPS Current Location Detection
  const handleFetchCurrentLocation = () => {
    if (!navigator.geolocation) {
      toast.error('Geolocation is not supported by your browser.');
      return;
    }
    setDetectingLocation(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = parseFloat(pos.coords.latitude.toFixed(6));
        const lon = parseFloat(pos.coords.longitude.toFixed(6));
        setLatitude(lat);
        setLongitude(lon);
        setSelectedAreaId('current-gps');

        try {
          const res = await emergencySmsAPI.reverseGeocode(lat, lon);
          const detectedName = res.data?.area_name || `Location (${lat}, ${lon})`;
          setLocationName(detectedName);
          setTargetArea(detectedName);
          toast.success(`Current location detected: ${detectedName}`);
        } catch {
          const fallback = `Current GPS Location (${lat}, ${lon})`;
          setLocationName(fallback);
          setTargetArea('');
          toast.success(`Coordinates detected: ${lat}, ${lon}`);
        } finally {
          setDetectingLocation(false);
        }
      },
      (err) => {
        setDetectingLocation(false);
        let msg = 'Could not access device location.';
        if (err.code === 1) msg = 'Location permission denied. Please allow location access or choose an area.';
        else if (err.code === 2) msg = 'Location position unavailable from GPS.';
        else if (err.code === 3) msg = 'Location detection timed out.';
        toast.error(msg);
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 30000 }
    );
  };

  // Predefined Area Selection
  const handleSelectArea = (areaId) => {
    setSelectedAreaId(areaId);
    if (!areaId || areaId === 'custom') return;
    if (areaId === 'current-gps') {
      handleFetchCurrentLocation();
      return;
    }

    const area = availableAreas.find((a) => a.id === areaId) || PRESET_ZONES.find((a) => a.id === areaId);
    if (area) {
      setLocationName(area.name);
      setTargetArea(area.city || area.name);
      if (area.latitude && area.longitude) {
        setLatitude(parseFloat(area.latitude));
        setLongitude(parseFloat(area.longitude));
      }
      if (area.default_radius && !dynamicRadius) {
        setRadiusKm(area.default_radius);
      }
      setSearchDropdownOpen(false);
      toast.success(`Target area set: ${area.name}`);
    }
  };

  // Type Area Name Search
  const handleSearchArea = async (term) => {
    const q = term !== undefined ? term : targetArea;
    if (!q || q.trim().length < 2) {
      setAreaSearchResults([]);
      setSearchDropdownOpen(false);
      return;
    }
    setAreaSearchLoading(true);
    try {
      const res = await emergencySmsAPI.searchArea(q.trim());
      setAreaSearchResults(res.data || []);
      setSearchDropdownOpen(true);
    } catch {
      setAreaSearchResults([]);
    } finally {
      setAreaSearchLoading(false);
    }
  };

  // Select Search Autocomplete Result
  const handleSelectSearchResult = (result) => {
    setLocationName(result.display_name || result.name);
    setTargetArea(result.name);
    if (result.latitude && result.longitude) {
      setLatitude(parseFloat(result.latitude.toFixed(6)));
      setLongitude(parseFloat(result.longitude.toFixed(6)));
    }
    setAreaSearchResults([]);
    setSearchDropdownOpen(false);
    setSelectedAreaId('searched');
    toast.success(`Target area pinned: ${result.name}`);
  };

  // Master ON/OFF Switch
  const handleToggleMaster = async () => {
    const nextState = !status?.master_enabled;
    const actionLabel = nextState ? 'enable' : 'disable';
    if (!window.confirm(`Are you sure you want to ${actionLabel.toUpperCase()} the Emergency SMS System? ${nextState ? 'Broadcasting will be operational.' : 'No automated or manual broadcasts will be delivered while disabled.'}`)) {
      return;
    }
    try {
      const res = await emergencySmsAPI.toggleMaster(nextState);
      setStatus(res.data);
      toast.success(nextState ? 'Emergency SMS System Enabled' : 'Emergency SMS System Disabled');
      loadData();
    } catch (err) {
      toastError(err);
    }
  };

  // Template Selection
  const handleSelectTemplate = (e) => {
    const tId = e.target.value;
    setSelectedTemplateId(tId);
    const chosen = templates.find((t) => t.template_id === tId);
    if (chosen) {
      setMessageText(chosen.message_content);
      if (chosen.severity && SEVERITY_CONFIG[chosen.severity]) {
        setSeverity(chosen.severity);
      }
    }
  };

  // Insert placeholder into message
  const insertPlaceholder = (tag) => {
    setMessageText((prev) => `${prev} ${tag}`);
  };

  // AI Message Generator
  const handleGenerateAI = async () => {
    setAiGenerating(true);
    try {
      const payload = {
        severity,
        location_name: locationName,
        latitude: parseFloat(latitude),
        longitude: parseFloat(longitude),
        status: 'active',
      };
      const res = await emergencySmsAPI.generateAIMessage(payload);
      if (res.data?.generated_message) {
        setMessageText(res.data.generated_message);
        setAiReasoning(res.data.reasoning || 'Contextual telemetry synthesis applied.');
        toast.success('AI emergency alert generated successfully.');
      }
    } catch (err) {
      toastError(err);
    } finally {
      setAiGenerating(false);
    }
  };

  // Preview Broadcast Action
  const handlePreviewBroadcast = async () => {
    if (!messageText.trim()) {
      toast.error('Please compose an emergency message before previewing.');
      return;
    }
    try {
      const payload = {
        severity,
        latitude: parseFloat(latitude),
        longitude: parseFloat(longitude),
        location_name: locationName,
        target_area: targetArea || locationName || null,
        target_mode: targetMode,
        message: messageText,
        sending_mode: sendingMode,
        radius_km: parseFloat(radiusKm),
        use_dynamic_radius: dynamicRadius,
        affected_user_id: affectedUserId ? parseInt(affectedUserId, 10) : null,
      };
      const res = await emergencySmsAPI.previewBroadcast(payload);
      setPreviewData(res.data);
      setCriticalConfirmed(false);
      setPreviewModalOpen(true);
    } catch (err) {
      toastError(err);
    }
  };

  // Execute Broadcast Action
  const handleConfirmBroadcast = async () => {
    if (!previewData) return;
    if (previewData.severity === 'CRITICAL' && !criticalConfirmed) {
      toast.error('Critical emergencies require explicit confirmation checkbox.');
      return;
    }
    setBroadcasting(true);
    try {
      const res = await emergencySmsAPI.broadcast(previewData);
      toast.success(res.data.message || 'Emergency SMS Broadcast Initiated!');
      setPreviewModalOpen(false);
      setPreviewData(null);
      await loadData();
      setActiveTab('history');
    } catch (err) {
      toastError(err);
    } finally {
      setBroadcasting(false);
    }
  };

  // Send Test SMS
  const handleSendTestSMS = async () => {
    if (!testPhone.trim()) {
      toast.error('Please enter a valid phone number for testing.');
      return;
    }
    setTestSending(true);
    try {
      const res = await emergencySmsAPI.testSMS({
        phone: testPhone,
        message: `TEST ALERT: FloodMonitor emergency broadcast test to ${testPhone}. Status: Operational.`,
      });
      if (res.data?.success) {
        toast.success(`Test SMS delivered successfully (ID: ${res.data.request_id || 'OK'})`);
        loadData();
      } else {
        toast.error(res.data?.error || 'Test SMS failed');
      }
    } catch (err) {
      toastError(err);
    } finally {
      setTestSending(false);
    }
  };

  // Target User from Audience Table in Composer
  const handleTargetUserInAlert = (user) => {
    setTargetMode('LOCATION');
    const loc = user.city || user.address || '';
    setTargetArea(loc);
    setLocationName(loc || user.full_name);
    setActiveTab('composer');
    toast.success(`Target area set to ${loc || user.full_name}`);
  };

  // Broadcast to All Filtered Users
  const handleBroadcastToFiltered = () => {
    if (userLocationFilter !== 'all') {
      setTargetMode('LOCATION');
      setTargetArea(userLocationFilter);
      setLocationName(userLocationFilter);
    } else {
      setTargetMode('ALL');
      setLocationName('All Registered Citizens');
    }
    setActiveTab('composer');
    toast.success('Audience selected. Compose and preview your alert.');
  };

  // Save Settings / Provider Configuration
  const handleSaveSettings = async () => {
    try {
      const updates = {
        dynamic_radius_enabled: dynamicRadius,
        severity_radius_configuration: severityRadii,
        provider_configuration: {
          provider: providerType,
        },
      };
      const res = await emergencySmsAPI.updateSettings(updates);
      setStatus(res.data);
      setProviderModalOpen(false);
      toast.success('Emergency SMS settings saved successfully.');
    } catch (err) {
      toastError(err);
    }
  };

  // Retry Failed Alert
  const handleRetryFailed = async (alertId) => {
    setRetryingId(alertId);
    try {
      const res = await emergencySmsAPI.retryFailed(alertId);
      toast.success(res.data.message || 'Retrying failed dispatches...');
      loadData();
    } catch (err) {
      toastError(err);
    } finally {
      setRetryingId(null);
    }
  };

  // Character & Segment Calculations
  const charCount = messageText.length;
  const estimatedSegments = charCount === 0 ? 0 : charCount <= 160 ? 1 : Math.ceil(charCount / 153);
  const costPerSms = status?.provider_configuration?.cost_per_sms || 0.25;
  const estimatedTotalCost = (
    (recipientSummary?.total_eligible || 0) * estimatedSegments * costPerSms
  ).toFixed(2);

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      {/* ── Page Header & Master Action Bar ── */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-2 border-b border-slate-200 dark:border-slate-800">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white flex items-center gap-2">
              <ShieldAlert className="w-7 h-7 text-red-500" />
              Emergency SMS Control Center
            </h1>
            <span
              className={`px-2.5 py-0.5 rounded-full text-xs font-bold uppercase tracking-wider border ${
                status?.master_enabled
                  ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30'
                  : 'bg-slate-500/10 text-slate-500 dark:text-slate-400 border-slate-500/30'
              }`}
            >
              {status?.master_enabled ? 'System Active' : 'System Disabled'}
            </span>
          </div>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Authoritative broadcast dispatch, AI incident drafting, and proximity-targeted SMS early warnings.
          </p>
        </div>

        {/* Master Switch & Provider Setting Trigger */}
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => setProviderModalOpen(true)}
            className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-700 shadow-sm"
          >
            <Settings className="w-4 h-4 text-slate-500" />
            Provider Settings
          </button>

          <button
            type="button"
            onClick={handleToggleMaster}
            className={`flex items-center gap-2 px-4 py-2.5 rounded-xl font-bold text-xs uppercase tracking-wider transition-all shadow-md ${
              status?.master_enabled
                ? 'bg-red-600 hover:bg-red-700 text-white shadow-red-500/20'
                : 'bg-emerald-600 hover:bg-emerald-700 text-white shadow-emerald-500/20'
            }`}
          >
            <Power className="w-4 h-4" />
            {status?.master_enabled ? 'Turn Master OFF' : 'Enable Master SMS'}
          </button>

          <button
            type="button"
            onClick={() => loadData(true)}
            disabled={refreshing}
            className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300 transition-colors"
            title="Refresh"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* ── Section A: Stat Cards & Provider Status Banner ── */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard
          title="Master SMS Status"
          value={status?.master_enabled ? 'ENABLED' : 'OFF'}
          color={status?.master_enabled ? 'green' : 'slate'}
          subtitle={status?.master_enabled ? 'Live broadcasts allowed' : 'All broadcasting blocked'}
          icon={Radio}
        />
        <StatCard
          title="Total Dispatched"
          value={status?.total_sent ?? 0}
          color="blue"
          subtitle={`Cost: ₹ ${(status?.total_sent * costPerSms).toFixed(2)}`}
          icon={Send}
        />
        <StatCard
          title="Failed Messages"
          value={status?.total_failed ?? 0}
          color={status?.total_failed > 0 ? 'red' : 'slate'}
          subtitle={status?.total_failed > 0 ? 'Eligible for retry' : '0 failures recorded'}
          icon={XCircle}
        />
        <StatCard
          title="Last Broadcast"
          value={status?.last_broadcast_time ? formatDate(status.last_broadcast_time) : 'Never'}
          color="amber"
          subtitle={providerType === 'exotel' ? 'Via Live Gateway' : 'Via Simulation'}
          icon={Clock}
        />
      </div>

      {/* Provider Connectivity Banner */}
      <div className="p-4 rounded-2xl border border-blue-200 dark:border-blue-900/50 bg-blue-50/50 dark:bg-blue-950/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-blue-600 text-white flex items-center justify-center font-bold">
            SMS
          </div>
          <div>
            <div className="font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-2">
              <span>Gateway: {providerType === 'exotel' ? 'LIVE SMS GATEWAY' : 'SIMULATION MODE'}</span>
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-mono">
                {status?.provider_connection?.connected ? 'Online' : 'Active'}
              </span>
            </div>
            <p className="text-slate-500 dark:text-slate-400 mt-0.5">
              {status?.provider_connection?.mode || (providerType === 'exotel' ? 'Live SMS Gateway (Exotel)' : 'Simulation Mode')} · Status: Ready
            </p>
          </div>
        </div>

        {/* Quick Test SMS Trigger */}
        <div className="flex items-center gap-2">
          <input
            type="tel"
            placeholder="Test phone (10 digits)"
            value={testPhone}
            onChange={(e) => setTestPhone(e.target.value)}
            className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 w-44"
          />
          <button
            type="button"
            onClick={handleSendTestSMS}
            disabled={testSending || !testPhone}
            className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium flex items-center gap-1 disabled:opacity-50"
          >
            {testSending ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
            Test SMS
          </button>
        </div>
      </div>

      {/* ── Navigation Tabs: Composer, Registered Users, History, Audit Logs ── */}
      <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-sm font-semibold overflow-x-auto">
        <button
          type="button"
          onClick={() => setActiveTab('composer')}
          className={`pb-3 relative transition-colors whitespace-nowrap ${
            activeTab === 'composer'
              ? 'text-blue-600 dark:text-cyan-400'
              : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
          }`}
        >
          Emergency Broadcast Composer
          {activeTab === 'composer' && (
            <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-blue-600 dark:bg-cyan-400 rounded-full" />
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('users')}
          className={`pb-3 relative transition-colors whitespace-nowrap flex items-center gap-2 ${
            activeTab === 'users'
              ? 'text-blue-600 dark:text-cyan-400'
              : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
          }`}
        >
          <Users className="w-4 h-4" />
          Registered Users & Audience ({userMetrics.total_registered || registeredUsers.length})
          {activeTab === 'users' && (
            <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-blue-600 dark:bg-cyan-400 rounded-full" />
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('history')}
          className={`pb-3 relative transition-colors whitespace-nowrap ${
            activeTab === 'history'
              ? 'text-blue-600 dark:text-cyan-400'
              : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
          }`}
        >
          Broadcast Delivery History ({history.length})
          {activeTab === 'history' && (
            <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-blue-600 dark:bg-cyan-400 rounded-full" />
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('audit')}
          className={`pb-3 relative transition-colors whitespace-nowrap ${
            activeTab === 'audit'
              ? 'text-blue-600 dark:text-cyan-400'
              : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
          }`}
        >
          Admin Audit Trail ({auditLogs.length})
          {activeTab === 'audit' && (
            <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-blue-600 dark:bg-cyan-400 rounded-full" />
          )}
        </button>
      </div>

      {/* ─────────────────────────────────────────────────────────────
          TAB 1: EMERGENCY BROADCAST COMPOSER
      ───────────────────────────────────────────────────────────── */}
      {activeTab === 'composer' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left Column: Form & Configuration (8 Cols) */}
          <div className="lg:col-span-8 space-y-6">
            {/* Mode & Severity Selection Panel */}
            <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Broadcast Mode
                </span>
                <div className="inline-flex p-1 rounded-xl bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                  <button
                    type="button"
                    onClick={() => setSendingMode('manual')}
                    className={`flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                      sendingMode === 'manual'
                        ? 'bg-white dark:bg-slate-700 text-blue-600 dark:text-cyan-300 shadow-sm'
                        : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
                    }`}
                  >
                    <MessageSquare className="w-3.5 h-3.5" />
                    Manual Message Mode
                  </button>
                  <button
                    type="button"
                    onClick={() => setSendingMode('ai')}
                    className={`flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                      sendingMode === 'ai'
                        ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-sm'
                        : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
                    }`}
                  >
                    <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                    AI Emergency Generator
                  </button>
                </div>
              </div>

              {/* Severity Buttons */}
              <div>
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-2">
                  Emergency Severity Level
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {Object.entries(SEVERITY_CONFIG).map(([key, cfg]) => {
                    const active = severity === key;
                    return (
                      <button
                        key={key}
                        type="button"
                        onClick={() => setSeverity(key)}
                        className={`p-3 rounded-xl border text-center transition-all ${
                          active
                            ? `${cfg.bg} border-current ring-2 ring-current ring-opacity-20 font-bold scale-[1.02]`
                            : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300'
                        }`}
                      >
                        <div className="text-sm font-bold">{cfg.label}</div>
                        <div className="text-[11px] opacity-75 mt-0.5">
                          Radius: {severityRadii[key] || cfg.defaultRadius} KM
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Section B: Incident Location & Target Area Scope */}
              <div className="pt-4 border-t border-slate-100 dark:border-slate-800/60 space-y-4">
                {/* Target Scope Selection: All, By Location, Flood Risk Radius */}
                <div>
                  <label className="block text-xs font-bold text-slate-800 dark:text-slate-200 mb-2">
                    Target Recipient Scope
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <button
                      type="button"
                      onClick={() => setTargetMode('LOCATION')}
                      className={`p-3 rounded-xl border text-left transition-all ${
                        targetMode === 'LOCATION'
                          ? 'border-blue-600 bg-blue-50 dark:bg-blue-950/40 text-blue-900 dark:text-cyan-200 ring-2 ring-blue-500/20'
                          : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50 text-slate-700 dark:text-slate-300'
                      }`}
                    >
                      <div className="font-bold text-xs flex items-center gap-1.5">
                        <MapPin className="w-3.5 h-3.5 text-blue-600 dark:text-cyan-400" />
                        By Selected / Typed Area
                      </div>
                      <p className="text-[11px] text-slate-500 mt-1">
                        Send SMS strictly to users matching this location.
                      </p>
                    </button>

                    <button
                      type="button"
                      onClick={() => setTargetMode('AFFECTED_AREA')}
                      className={`p-3 rounded-xl border text-left transition-all ${
                        targetMode === 'AFFECTED_AREA'
                          ? 'border-blue-600 bg-blue-50 dark:bg-blue-950/40 text-blue-900 dark:text-cyan-200 ring-2 ring-blue-500/20'
                          : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50 text-slate-700 dark:text-slate-300'
                      }`}
                    >
                      <div className="font-bold text-xs flex items-center gap-1.5">
                        <Crosshair className="w-3.5 h-3.5 text-blue-600 dark:text-cyan-400" />
                        Flood Risk Radius (GPS)
                      </div>
                      <p className="text-[11px] text-slate-500 mt-1">
                        Send to users within {radiusKm} KM radius of coordinates.
                      </p>
                    </button>

                    <button
                      type="button"
                      onClick={() => setTargetMode('ALL')}
                      className={`p-3 rounded-xl border text-left transition-all ${
                        targetMode === 'ALL'
                          ? 'border-blue-600 bg-blue-50 dark:bg-blue-950/40 text-blue-900 dark:text-cyan-200 ring-2 ring-blue-500/20'
                          : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50 text-slate-700 dark:text-slate-300'
                      }`}
                    >
                      <div className="font-bold text-xs flex items-center gap-1.5">
                        <Radio className="w-3.5 h-3.5 text-blue-600 dark:text-cyan-400" />
                        All Registered Users
                      </div>
                      <p className="text-[11px] text-slate-500 mt-1">
                        Broadcast to all verified users nationwide.
                      </p>
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                  <label className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                    <MapPin className="w-4 h-4 text-red-500" />
                    Target Area & Geofence Selection
                  </label>
                  
                  {/* Current Location Fetch Button */}
                  <button
                    type="button"
                    onClick={handleFetchCurrentLocation}
                    disabled={detectingLocation}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-blue-50 dark:bg-blue-950/40 hover:bg-blue-100 dark:hover:bg-blue-900/60 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-cyan-300 text-xs font-semibold shadow-sm transition-all active:scale-95 disabled:opacity-50"
                  >
                    {detectingLocation ? (
                      <RefreshCw className="w-3.5 h-3.5 animate-spin text-blue-600 dark:text-cyan-400" />
                    ) : (
                      <Navigation className="w-3.5 h-3.5 text-blue-600 dark:text-cyan-400" />
                    )}
                    {detectingLocation ? 'Detecting GPS...' : 'Use My Current Location'}
                  </button>
                </div>

                {/* 1. Quick Select Known Area / Zone Dropdown */}
                <div>
                  <label className="block text-[11px] font-bold text-slate-600 dark:text-slate-400 mb-1">
                    Option A: Select Monitored Flood Zone or Area
                  </label>
                  <select
                    value={selectedAreaId}
                    onChange={(e) => handleSelectArea(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                  >
                    <option value="custom">-- Custom Area / Manual Coordinates --</option>
                    <option value="current-gps">📍 Current Device GPS Location</option>
                    <optgroup label="⚠️ High-Risk Flood Monitoring Zones">
                      <option value="adyar-basin">Adyar River Basin (Chennai)</option>
                      <option value="velachery-lake">Velachery Lake Zone (Chennai)</option>
                      <option value="guindy-ind">Guindy Industrial Area (Chennai)</option>
                      <option value="tambaram-south">Tambaram Lowlands (Chennai)</option>
                      <option value="chembarambakkam">Chembarambakkam Dam Area (Kanchipuram)</option>
                      <option value="redhills">Red Hills Reservoir (Tiruvallur)</option>
                      <option value="bidar-floodplain">Bidar District Flood Plain (Bidar)</option>
                    </optgroup>
                    {availableAreas.filter((a) => a.category === 'Telemetry Sensor').length > 0 && (
                      <optgroup label="📡 Telemetry Sensor Stations">
                        {availableAreas.filter((a) => a.category === 'Telemetry Sensor').map((s) => (
                          <option key={s.id} value={s.id}>{s.name}</option>
                        ))}
                      </optgroup>
                    )}
                    {availableAreas.filter((a) => a.category === 'Citizen Community').length > 0 && (
                      <optgroup label="👥 Registered Citizen Communities">
                        {availableAreas.filter((a) => a.category === 'Citizen Community').map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.city} ({c.registered_users} registered)
                          </option>
                        ))}
                      </optgroup>
                    )}
                  </select>

                  {/* Quick Chips for Top Flood Areas */}
                  <div className="flex flex-wrap items-center gap-1.5 mt-2">
                    <span className="text-[10px] text-slate-400 font-medium">Quick Select:</span>
                    {[
                      { id: 'adyar-basin', label: 'Adyar Basin' },
                      { id: 'velachery-lake', label: 'Velachery' },
                      { id: 'bidar-floodplain', label: 'Bidar' },
                      { id: 'chembarambakkam', label: 'Chembarambakkam' },
                      { id: 'guindy-ind', label: 'Guindy' },
                    ].map((chip) => (
                      <button
                        key={chip.id}
                        type="button"
                        onClick={() => handleSelectArea(chip.id)}
                        className={`px-2 py-0.5 rounded-lg text-[10px] font-semibold border transition-all ${
                          selectedAreaId === chip.id
                            ? 'bg-blue-600 text-white border-blue-600 shadow-sm'
                            : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-200 dark:hover:bg-slate-700'
                        }`}
                      >
                        {chip.label}
                      </button>
                    ))}
                  </div>
                </div>

                {/* 2. Type Area Name with Live Autocomplete / Search */}
                <div className="relative">
                  <label className="block text-[11px] font-bold text-slate-600 dark:text-slate-400 mb-1">
                    Option B: Type Area / City / Neighborhood Name
                  </label>
                  <div className="flex gap-2">
                    <div className="relative flex-1">
                      <input
                        type="text"
                        value={targetArea}
                        onChange={(e) => {
                          setTargetArea(e.target.value);
                          setLocationName(e.target.value);
                          if (e.target.value.length >= 2) {
                            handleSearchArea(e.target.value);
                          } else {
                            setAreaSearchResults([]);
                            setSearchDropdownOpen(false);
                          }
                        }}
                        onFocus={() => {
                          if (areaSearchResults.length > 0) setSearchDropdownOpen(true);
                        }}
                        className="w-full px-3 py-2 pl-8 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                        placeholder="Type area (e.g. Bidar, Velachery, Basaweswar, Adyar)..."
                      />
                      <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-3" />
                    </div>
                    <button
                      type="button"
                      onClick={() => handleSearchArea()}
                      disabled={areaSearchLoading || !targetArea.trim()}
                      className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 border border-slate-300 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 disabled:opacity-50"
                    >
                      {areaSearchLoading ? (
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Crosshair className="w-3.5 h-3.5 text-blue-500" />
                      )}
                      Pin Coordinates
                    </button>
                  </div>

                  {/* Autocomplete Dropdown */}
                  {searchDropdownOpen && areaSearchResults.length > 0 && (
                    <div className="absolute left-0 right-0 top-full mt-1 z-30 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl shadow-xl max-h-48 overflow-y-auto">
                      {areaSearchResults.map((res, idx) => (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => handleSelectSearchResult(res)}
                          className="w-full text-left px-3 py-2 text-xs hover:bg-blue-50 dark:hover:bg-slate-700/60 flex items-center justify-between border-b border-slate-100 dark:border-slate-700/40 last:border-0"
                        >
                          <div>
                            <div className="font-bold text-slate-800 dark:text-white flex items-center gap-1.5">
                              <MapPin className="w-3 h-3 text-red-500 flex-shrink-0" />
                              {res.name}
                            </div>
                            <div className="text-[10px] text-slate-500 truncate max-w-sm">
                              {res.display_name}
                            </div>
                          </div>
                          <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300 font-mono">
                            {res.category || 'Area'}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                    💡 Typing an area targets registered citizens in that locality (by address/city) as well as within the incident broadcast radius.
                  </p>
                </div>

                {/* 3. Coordinates & Radius Controls */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-100 dark:border-slate-800/40">
                  <div>
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1">
                      Incident Coordinates (Lat & Lon)
                    </label>
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        type="number"
                        step="0.0001"
                        value={latitude}
                        onChange={(e) => setLatitude(parseFloat(e.target.value) || 0)}
                        className="px-2.5 py-1.5 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                        placeholder="Latitude"
                      />
                      <input
                        type="number"
                        step="0.0001"
                        value={longitude}
                        onChange={(e) => setLongitude(parseFloat(e.target.value) || 0)}
                        className="px-2.5 py-1.5 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                        placeholder="Longitude"
                      />
                    </div>
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-xs font-bold text-slate-700 dark:text-slate-300">
                        Broadcast Radius (KM)
                      </label>
                      <label className="flex items-center gap-1 text-[11px] text-slate-500 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={dynamicRadius}
                          onChange={(e) => setDynamicRadius(e.target.checked)}
                          className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                        />
                        Dynamic
                      </label>
                    </div>
                    <input
                      type="number"
                      step="0.5"
                      min="0.5"
                      max="50"
                      disabled={dynamicRadius}
                      value={radiusKm}
                      onChange={(e) => setRadiusKm(parseFloat(e.target.value) || 1)}
                      className="w-full px-2.5 py-1.5 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white disabled:opacity-60"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1">
                    Affected Registered User ID (Optional)
                  </label>
                  <input
                    type="number"
                    value={affectedUserId}
                    onChange={(e) => setAffectedUserId(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    placeholder="Specific victim/citizen ID to include regardless of distance"
                  />
                </div>
              </div>
            </div>

            {/* AI Generator Panel (shown when AI mode is active) */}
            {sendingMode === 'ai' && (
              <div className="p-5 rounded-2xl border border-indigo-200 dark:border-indigo-900/50 bg-gradient-to-br from-indigo-50/50 to-purple-50/20 dark:from-indigo-950/20 dark:to-purple-950/10 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center">
                      <Sparkles className="w-4 h-4" />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                        AI Emergency Message Synthesis
                      </h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        Synthesizes live water levels, rainfall intensity, and LSTM forecasts into plain text.
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={handleGenerateAI}
                    disabled={aiGenerating}
                    className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold shadow-md shadow-indigo-500/20 disabled:opacity-50"
                  >
                    {aiGenerating ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                    {aiGenerating ? 'Drafting Alert...' : 'Generate AI Message'}
                  </button>
                </div>

                {aiReasoning && (
                  <div className="p-3 rounded-xl bg-indigo-100/60 dark:bg-indigo-900/30 border border-indigo-200 dark:border-indigo-800 text-xs text-indigo-900 dark:text-indigo-200">
                    <span className="font-bold">AI Rationale:</span> {aiReasoning}
                  </div>
                )}
                <p className="text-[11px] text-slate-500 dark:text-slate-400 italic">
                  * Safety Rule: AI will NOT independently send messages. The generated draft must be reviewed, edited, and approved by an administrator before broadcasting.
                </p>
              </div>
            )}

            {/* Message Editor Panel */}
            <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <label className="text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-2">
                  <MessageSquare className="w-4 h-4 text-blue-500" />
                  Emergency Message Editor
                </label>

                {/* Template Selector */}
                {templates.length > 0 && (
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-slate-500">Template:</span>
                    <select
                      value={selectedTemplateId}
                      onChange={handleSelectTemplate}
                      className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-200"
                    >
                      <option value="">Select a pre-approved template...</option>
                      {templates.map((tpl) => (
                        <option key={tpl.template_id} value={tpl.template_id}>
                          {tpl.template_name} ({tpl.severity})
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>

              {/* Textarea */}
              <div className="relative">
                <textarea
                  rows={4}
                  value={messageText}
                  onChange={(e) => setMessageText(e.target.value)}
                  className="w-full p-3.5 text-sm rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 focus:border-transparent font-mono"
                  placeholder="Type emergency alert message here..."
                />
                <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 mt-1 px-1">
                  <span>
                    Length: <strong className="text-slate-700 dark:text-slate-200">{charCount}</strong> chars ·{' '}
                    <strong className="text-slate-700 dark:text-slate-200">{estimatedSegments}</strong> segment
                    {estimatedSegments !== 1 ? 's' : ''} (GSM 03.38)
                  </span>
                  {charCount > 160 && (
                    <span className="text-amber-500 font-semibold">Multi-part SMS concatenated</span>
                  )}
                </div>
              </div>

              {/* Placeholder Insert Chips */}
              <div>
                <span className="text-[11px] font-bold text-slate-400 uppercase tracking-wider block mb-1.5">
                  Click to insert dynamic placeholder:
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {PLACEHOLDERS.map((p) => (
                    <button
                      key={p.tag}
                      type="button"
                      onClick={() => insertPlaceholder(p.tag)}
                      title={p.desc}
                      className="px-2 py-1 rounded-md text-[11px] font-mono bg-slate-100 hover:bg-blue-100 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 transition-colors"
                    >
                      {p.tag}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* Right Column: Recipient Breakdown & Mobile Live Preview (4 Cols) */}
          <div className="lg:col-span-4 space-y-6">
            {/* Recipient Targeting Summary Card */}
            <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
                  <Users className="w-4 h-4 text-blue-500" />
                  Audience Targeting Summary
                </h3>
                {calculatingRecipients && <RefreshCw className="w-3.5 h-3.5 animate-spin text-blue-500" />}
              </div>

              <div className="space-y-2.5 text-xs">
                <div className="flex justify-between items-center p-2.5 rounded-xl bg-blue-50/70 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900/50">
                  <span className="font-semibold text-blue-900 dark:text-blue-200">Total Eligible Recipients</span>
                  <span className="font-black text-base text-blue-700 dark:text-cyan-400">
                    {recipientSummary?.total_eligible ?? 0}
                  </span>
                </div>

                <div className="flex justify-between items-center px-2 py-1 text-slate-600 dark:text-slate-400">
                  <span>Affected Registered Users:</span>
                  <span className="font-semibold text-slate-900 dark:text-white">
                    {recipientSummary?.affected_registered ?? 0}
                  </span>
                </div>

                <div className="flex justify-between items-center px-2 py-1 text-slate-600 dark:text-slate-400">
                  <span>Nearby In-Radius Users ({radiusKm} km):</span>
                  <span className="font-semibold text-slate-900 dark:text-white">
                    {recipientSummary?.nearby_registered ?? 0}
                  </span>
                </div>

                {targetArea && (
                  <div className="flex justify-between items-center px-2 py-1 text-indigo-700 dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/30 rounded-lg">
                    <span className="truncate max-w-[180px]">Matched in Area ("{targetArea}"):</span>
                    <span className="font-bold">
                      {recipientSummary?.area_matched_registered ?? 0}
                    </span>
                  </div>
                )}

                <div className="flex justify-between items-center px-2 py-1 text-slate-400 dark:text-slate-500">
                  <span>Excluded (Opted Out):</span>
                  <span>{recipientSummary?.opted_out_count ?? 0}</span>
                </div>

                <div className="flex justify-between items-center px-2 py-1 text-slate-400 dark:text-slate-500">
                  <span>Excluded (Invalid/Missing Phone):</span>
                  <span>{recipientSummary?.invalid_phone_count ?? 0}</span>
                </div>

                <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex justify-between items-center font-semibold text-slate-700 dark:text-slate-300">
                  <span>Estimated Total Cost:</span>
                  <span className="font-bold text-emerald-600 dark:text-emerald-400">
                    ₹ {estimatedTotalCost}
                  </span>
                </div>
              </div>

              <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 text-[11px] text-slate-500 dark:text-slate-400">
                🔒 Privacy Guard: Notifications are strictly restricted to registered users in proximity who opted in.
              </div>
            </div>

            {/* Mobile Phone Mockup Preview */}
            <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-3">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
                <Smartphone className="w-4 h-4 text-purple-500" />
                Live Recipient Phone Preview
              </h3>

              {/* Smartphone Frame */}
              <div className="w-full bg-slate-100 dark:bg-slate-950 p-4 rounded-3xl border-4 border-slate-300 dark:border-slate-800 shadow-inner">
                <div className="text-center text-[10px] text-slate-400 font-mono mb-2">
                  DISASTER EMERGENCY BROADCAST
                </div>

                {/* SMS Chat Bubble */}
                <div className="bg-white dark:bg-slate-800 p-3 rounded-2xl rounded-tl-sm shadow-sm border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-slate-100 leading-relaxed font-sans">
                  <div className="flex items-center justify-between text-[10px] text-red-600 dark:text-red-400 font-bold mb-1">
                    <span>GOVT FLOOD ALERT</span>
                    <span>NOW</span>
                  </div>
                  <p>{messageText || 'Message preview will appear here...'}</p>
                </div>
              </div>

              {/* Primary Dispatch Action Button */}
              <button
                type="button"
                onClick={handlePreviewBroadcast}
                className="w-full py-3 px-4 rounded-xl font-bold text-sm bg-gradient-to-r from-red-600 to-rose-600 hover:from-red-700 hover:to-rose-700 text-white shadow-lg shadow-red-500/25 flex items-center justify-center gap-2 transition-all transform active:scale-95"
              >
                <Eye className="w-4 h-4" />
                Review & Confirm Broadcast
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          TAB 2: REGISTERED USERS & AUDIENCE MANAGEMENT
      ───────────────────────────────────────────────────────────── */}
      {activeTab === 'users' && (
        <div className="space-y-6">
          {/* Header & Description */}
          <div className="glass-card p-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <Users className="w-5 h-5 text-indigo-500" />
                  Registered Citizens & Audience Management
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Live registered citizens retrieved directly from the database for targeted flood warning dispatches.
                </p>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleBroadcastToFiltered}
                  className="px-3.5 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-700 text-white flex items-center gap-2 shadow-sm transition-all active:scale-95"
                >
                  <Send className="w-3.5 h-3.5" />
                  Broadcast Alert to Filtered Users
                </button>
                <button
                  type="button"
                  onClick={loadRegisteredUsers}
                  disabled={loadingUsers}
                  className="p-2 rounded-xl border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                  title="Refresh User List"
                >
                  <RefreshCw className={`w-4 h-4 ${loadingUsers ? 'animate-spin' : ''}`} />
                </button>
              </div>
            </div>
          </div>

          {/* 3 Metric Stat Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-4 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm flex items-center gap-3.5">
              <div className="w-11 h-11 rounded-xl bg-blue-50 dark:bg-blue-950/40 text-blue-600 dark:text-cyan-400 flex items-center justify-center">
                <Users className="w-5 h-5" />
              </div>
              <div>
                <p className="text-2xl font-bold text-slate-900 dark:text-white font-mono">
                  {userMetrics.total_registered}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">Total Registered Citizens</p>
              </div>
            </div>

            <div className="p-4 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm flex items-center gap-3.5">
              <div className="w-11 h-11 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
                <Smartphone className="w-5 h-5" />
              </div>
              <div>
                <p className="text-2xl font-bold text-slate-900 dark:text-white font-mono">
                  {userMetrics.total_with_phone}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">Valid Mobile Numbers</p>
              </div>
            </div>

            <div className="p-4 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm flex items-center gap-3.5">
              <div className="w-11 h-11 rounded-xl bg-amber-50 dark:bg-amber-950/40 text-amber-600 dark:text-amber-400 flex items-center justify-center">
                <MapPin className="w-5 h-5" />
              </div>
              <div>
                <p className="text-2xl font-bold text-slate-900 dark:text-white font-mono">
                  {userMetrics.total_with_location}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">Saved Locations in DB</p>
              </div>
            </div>
          </div>

          {/* Filter Bar: Search & Location Dropdown */}
          <div className="p-4 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm flex flex-col sm:flex-row gap-3 items-center">
            <div className="relative flex-1 w-full">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
                placeholder="Search citizens by name, mobile number, or location..."
                className="w-full pl-9 pr-3 py-2 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
              />
            </div>

            <div className="flex items-center gap-2 w-full sm:w-auto">
              <label className="text-xs font-semibold text-slate-500 whitespace-nowrap">
                Location Filter:
              </label>
              <select
                value={userLocationFilter}
                onChange={(e) => setUserLocationFilter(e.target.value)}
                className="px-3 py-2 rounded-xl text-xs border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white w-full sm:w-48"
              >
                <option value="all">All Locations ({userMetrics.total_registered})</option>
                {userMetrics.cities.map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Registered Users Table */}
          <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-4">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Registered Citizens ({registeredUsers.length} displayed)
              </h4>
              <span className="text-xs text-slate-400">
                Sorted by most recent registration
              </span>
            </div>

            {loadingUsers ? (
              <div className="py-12 flex flex-col items-center justify-center gap-2 text-slate-400">
                <RefreshCw className="w-6 h-6 animate-spin text-blue-500" />
                <span className="text-xs">Loading citizens from database...</span>
              </div>
            ) : registeredUsers.length === 0 ? (
              <EmptyState
                icon={Users}
                title="No Citizens Found"
                description="No registered citizens match your current search or location filter."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500 border-b border-slate-200 dark:border-slate-800">
                    <tr>
                      <th className="p-3">Citizen Name & Contact</th>
                      <th className="p-3">Mobile Number</th>
                      <th className="p-3">Registered Location</th>
                      <th className="p-3">Alert Opt-in</th>
                      <th className="p-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {registeredUsers.map((u) => (
                      <tr key={u.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors">
                        <td className="p-3">
                          <div className="font-bold text-slate-900 dark:text-white">{u.full_name}</div>
                          <div className="text-[11px] text-slate-500">{u.email}</div>
                          <span className="inline-block mt-1 px-1.5 py-0.5 rounded text-[10px] bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                            {u.role || 'public_user'}
                          </span>
                        </td>
                        <td className="p-3 font-mono">
                          <div className="font-semibold text-slate-800 dark:text-slate-200">
                            {u.phone || 'Missing Phone'}
                          </div>
                          {u.has_valid_phone ? (
                            <span className="text-[10px] text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                              <CheckCircle2 className="w-3 h-3" /> Valid format
                            </span>
                          ) : (
                            <span className="text-[10px] text-amber-500 flex items-center gap-1">
                              <XCircle className="w-3 h-3" /> Invalid / Missing
                            </span>
                          )}
                        </td>
                        <td className="p-3">
                          <div className="font-medium text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                            <MapPin className="w-3.5 h-3.5 text-red-500 flex-shrink-0" />
                            {u.location || 'Not Specified'}
                          </div>
                          {u.city && (
                            <div className="text-[10px] text-slate-400 ml-5">
                              City: {u.city} {u.state ? `(${u.state})` : ''}
                            </div>
                          )}
                        </td>
                        <td className="p-3">
                          {u.notification_enabled ? (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300">
                              Alerts Enabled
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 dark:bg-slate-800 text-slate-500">
                              Opted Out
                            </span>
                          )}
                        </td>
                        <td className="p-3 text-right">
                          <button
                            type="button"
                            onClick={() => handleTargetUserInAlert(u)}
                            className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-blue-50 dark:bg-blue-950/40 text-blue-600 dark:text-cyan-400 hover:bg-blue-100 dark:hover:bg-blue-900/60 transition-colors inline-flex items-center gap-1.5"
                          >
                            <Send className="w-3 h-3" />
                            Target in Alert
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          TAB 3: BROADCAST DELIVERY HISTORY
      ───────────────────────────────────────────────────────────── */}
      {activeTab === 'history' && (
        <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Broadcast Delivery History
            </h3>
            <button
              type="button"
              onClick={() => loadData(true)}
              className="p-1.5 text-xs text-slate-500 hover:text-slate-900 dark:hover:text-white"
            >
              Refresh
            </button>
          </div>

          {history.length === 0 ? (
            <EmptyState
              icon={Send}
              title="No Broadcasts Found"
              description="Past emergency broadcasts and delivery reports will appear here."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="p-3">Event ID</th>
                    <th className="p-3">Severity</th>
                    <th className="p-3">Location & Radius</th>
                    <th className="p-3">Recipients</th>
                    <th className="p-3">Delivery Status</th>
                    <th className="p-3">Timestamp</th>
                    <th className="p-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {history.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                      <td className="p-3 font-mono font-bold text-blue-600 dark:text-cyan-400">
                        {item.event_id}
                      </td>
                      <td className="p-3">
                        <span
                          className={`px-2 py-0.5 rounded-full font-bold text-[10px] ${
                            SEVERITY_CONFIG[item.severity]?.bg || 'bg-slate-100'
                          }`}
                        >
                          {item.severity}
                        </span>
                      </td>
                      <td className="p-3 text-slate-700 dark:text-slate-300">
                        <div className="font-semibold">{item.location_name}</div>
                        <div className="text-[11px] text-slate-400">{item.radius_km} KM zone</div>
                      </td>
                      <td className="p-3">
                        <div>Sent: <strong className="text-emerald-600">{item.total_sent}</strong> / {item.total_recipients}</div>
                        {item.total_failed > 0 && (
                          <div className="text-red-500">Failed: {item.total_failed}</div>
                        )}
                      </td>
                      <td className="p-3">
                        <span
                          className={`px-2 py-0.5 rounded-md font-bold text-[10px] uppercase ${
                            item.broadcast_status === 'completed'
                              ? 'bg-emerald-100 dark:bg-emerald-900/30 text-emerald-600'
                              : item.broadcast_status === 'failed'
                              ? 'bg-red-100 dark:bg-red-900/30 text-red-600'
                              : 'bg-amber-100 dark:bg-amber-900/30 text-amber-600'
                          }`}
                        >
                          {item.broadcast_status}
                        </span>
                      </td>
                      <td className="p-3 text-slate-500 font-mono text-[11px]">
                        {formatDate(item.broadcast_at || item.created_at)}
                      </td>
                      <td className="p-3">
                        {item.total_failed > 0 && (
                          <button
                            type="button"
                            onClick={() => handleRetryFailed(item.id)}
                            disabled={retryingId === item.id}
                            className="px-2.5 py-1 rounded-md text-[11px] font-bold bg-amber-500 hover:bg-amber-600 text-white flex items-center gap-1"
                          >
                            <RotateCcw className={`w-3 h-3 ${retryingId === item.id ? 'animate-spin' : ''}`} />
                            Retry Failed
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          TAB 3: ADMIN AUDIT LOGS
      ───────────────────────────────────────────────────────────── */}
      {activeTab === 'audit' && (
        <div className="p-5 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm space-y-4">
          <h3 className="text-base font-bold text-slate-900 dark:text-white">
            Administrative Audit History
          </h3>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500 border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="p-3">Timestamp</th>
                  <th className="p-3">Admin</th>
                  <th className="p-3">Action</th>
                  <th className="p-3">Payload / Modification</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 font-mono text-[11px]">
                {auditLogs.map((log) => (
                  <tr key={log.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="p-3 text-slate-500">{formatDate(log.timestamp)}</td>
                    <td className="p-3 font-semibold text-slate-800 dark:text-slate-200">{log.admin_email}</td>
                    <td className="p-3">
                      <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 font-bold text-blue-600 dark:text-cyan-400">
                        {log.action}
                      </span>
                    </td>
                    <td className="p-3 max-w-md truncate text-slate-600 dark:text-slate-400">
                      {JSON.stringify(log.new_value || log.previous_value || {})}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          MODAL: BROADCAST CONFIRMATION (CRITICAL REVIEW)
      ───────────────────────────────────────────────────────────── */}
      {previewModalOpen && previewData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-fade-in">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-xl w-full p-6 shadow-2xl space-y-5">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-red-600 text-white flex items-center justify-center">
                  <ShieldAlert className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">
                    Emergency Broadcast Confirmation
                  </h3>
                  <p className="text-xs text-slate-500 font-mono">
                    ID: {previewData.event_id}
                  </p>
                </div>
              </div>
              <span
                className={`px-3 py-1 rounded-full text-xs font-black uppercase ${
                  SEVERITY_CONFIG[previewData.severity]?.bg
                }`}
              >
                {previewData.severity}
              </span>
            </div>

            {/* Target & Scope Details */}
            <div className="grid grid-cols-2 gap-3 p-3 rounded-2xl bg-slate-50 dark:bg-slate-800/50 text-xs">
              <div>
                <span className="text-slate-400 block">Incident Location:</span>
                <strong className="text-slate-800 dark:text-white">{previewData.location_name}</strong>
              </div>
              <div>
                <span className="text-slate-400 block">Target Area / Scope:</span>
                <strong className="text-indigo-600 dark:text-indigo-400 font-semibold">{previewData.target_area || 'Geofenced Radius'}</strong>
              </div>
              <div>
                <span className="text-slate-400 block">Broadcast Radius:</span>
                <strong className="text-slate-800 dark:text-white">{previewData.radius_km} KM</strong>
              </div>
              <div>
                <span className="text-slate-400 block">Eligible Recipients:</span>
                <strong className="text-blue-600 dark:text-cyan-400 text-sm">
                  {previewData.total_eligible_recipients} citizens
                </strong>
                {previewData.area_matched_registered > 0 && (
                  <span className="text-[10px] text-slate-500 block">
                    ({previewData.area_matched_registered} in {previewData.target_area})
                  </span>
                )}
              </div>
              <div>
                <span className="text-slate-400 block">Estimated Cost:</span>
                <strong className="text-emerald-600 dark:text-emerald-400 text-sm">
                  ₹ {previewData.estimated_cost}
                </strong>
              </div>
              <div>
                <span className="text-slate-400 block">SMS Segments:</span>
                <strong className="text-slate-700 dark:text-slate-300 font-mono">
                  {previewData.segments} ({previewData.char_count} chars)
                </strong>
              </div>
            </div>

            {/* Recipient Audience Preview List */}
            {previewData.recipients && previewData.recipients.length > 0 && (
              <div className="space-y-1.5">
                <span className="text-xs font-bold text-slate-500 uppercase tracking-wider flex items-center justify-between">
                  <span>Targeted Citizens Preview ({previewData.recipients.length}):</span>
                  <span className="text-[10px] text-slate-400 font-normal">Verified registered & opted in</span>
                </span>
                <div className="max-h-28 overflow-y-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 divide-y divide-slate-100 dark:divide-slate-800 text-[11px]">
                  {previewData.recipients.slice(0, 10).map((r, i) => (
                    <div key={i} className="px-3 py-1.5 flex items-center justify-between">
                      <div>
                        <span className="font-semibold text-slate-800 dark:text-slate-200">{r.full_name}</span>
                        <span className="text-slate-400 ml-1.5">({r.phone})</span>
                        {r.city && <span className="text-slate-500 ml-1.5 font-medium">· {r.city}</span>}
                      </div>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-mono ${
                        r.match_reason === 'area_name'
                          ? 'bg-indigo-100 dark:bg-indigo-900/40 text-indigo-700 dark:text-indigo-300'
                          : r.match_reason === 'radius_and_area'
                          ? 'bg-purple-100 dark:bg-purple-900/40 text-purple-700 dark:text-purple-300'
                          : 'bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300'
                      }`}>
                        {r.match_reason === 'area_name' ? 'Area Match' : r.match_reason === 'radius_and_area' ? 'Radius & Area' : 'Radius Match'}
                      </span>
                    </div>
                  ))}
                  {previewData.recipients.length > 10 && (
                    <div className="px-3 py-1 text-[10px] text-slate-400 text-center font-mono">
                      + {previewData.recipients.length - 10} more recipients in targeted zone
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Message Preview */}
            <div className="space-y-1.5">
              <span className="text-xs font-bold text-slate-500 uppercase tracking-wider">
                Approved SMS Content:
              </span>
              <div className="p-3.5 rounded-xl border border-red-200 dark:border-red-900/40 bg-red-50/40 dark:bg-red-950/20 text-xs text-slate-900 dark:text-slate-100 font-mono leading-relaxed">
                {previewData.preview_message}
              </div>
            </div>

            {/* Critical Confirmation Checkpoint */}
            {previewData.severity === 'CRITICAL' && (
              <div className="p-3.5 rounded-xl border-2 border-red-500 bg-red-500/10 text-xs space-y-2">
                <label className="flex items-start gap-2.5 cursor-pointer font-bold text-red-700 dark:text-red-400">
                  <input
                    type="checkbox"
                    checked={criticalConfirmed}
                    onChange={(e) => setCriticalConfirmed(e.target.checked)}
                    className="mt-0.5 rounded border-red-500 text-red-600 focus:ring-red-500"
                  />
                  <span>
                    I confirm that this is a verified, live life-safety CRITICAL flood event and authorize immediate mass SMS transmission.
                  </span>
                </label>
              </div>
            )}

            {/* Action Buttons */}
            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setPreviewModalOpen(false)}
                className="px-4 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300"
              >
                Cancel Broadcast
              </button>

              <button
                type="button"
                onClick={handleConfirmBroadcast}
                disabled={broadcasting || (previewData.severity === 'CRITICAL' && !criticalConfirmed)}
                className="px-5 py-2.5 rounded-xl text-xs font-bold bg-red-600 hover:bg-red-700 text-white shadow-lg shadow-red-500/30 flex items-center gap-1.5 disabled:opacity-50"
              >
                {broadcasting ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                Confirm and Send SMS
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          MODAL: PROVIDER CONFIGURATION
      ───────────────────────────────────────────────────────────── */}
      {providerModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-fade-in">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-lg w-full p-6 shadow-2xl space-y-4">
            <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <Settings className="w-5 h-5 text-slate-500" />
              SMS Gateway & Radius Settings
            </h3>

            <div className="space-y-3 text-xs">
              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1">
                  Active SMS Gateway Mode
                </label>
                <select
                  value={providerType}
                  onChange={(e) => setProviderType(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                >
                  <option value="exotel">Live SMS Gateway (Exotel)</option>
                  <option value="mock">Simulation Mode (Demo / Zero-Cost)</option>
                </select>
                <div className="mt-2 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                  <p className="text-[11px] text-slate-600 dark:text-slate-300 font-medium">
                    {providerType === 'exotel' ? (
                      <>
                        <span className="text-emerald-600 dark:text-emerald-400 font-bold">✓ Exotel Live Gateway: </span>
                        SMS notifications are dispatched via Exotel Singapore regional endpoint using server-side credentials configured in your environment.
                      </>
                    ) : (
                      <>
                        <span className="text-blue-600 dark:text-cyan-400 font-bold">✓ Simulation Mode: </span>
                        Notifications are simulated for demonstrations and unit tests with zero cost and realistic delivery logs.
                      </>
                    )}
                  </p>
                </div>
              </div>

              {/* Severity Radius Config */}
              <div className="pt-2 border-t border-slate-100 dark:border-slate-800">
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-2">
                  Severity Radius Thresholds (KM)
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {Object.keys(severityRadii).map((sev) => (
                    <div key={sev} className="flex items-center justify-between p-2 rounded-lg bg-slate-50 dark:bg-slate-800">
                      <span className="font-semibold text-slate-700 dark:text-slate-300">{sev}:</span>
                      <input
                        type="number"
                        step="0.5"
                        min="0.5"
                        max="50"
                        value={severityRadii[sev]}
                        onChange={(e) =>
                          setSeverityRadii((prev) => ({
                            ...prev,
                            [sev]: parseFloat(e.target.value) || 1,
                          }))
                        }
                        className="w-16 px-2 py-1 text-right rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white text-xs"
                      />
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2.5 pt-3">
              <button
                type="button"
                onClick={() => setProviderModalOpen(false)}
                className="px-4 py-2 rounded-xl text-xs font-semibold border border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-300"
              >
                Close
              </button>
              <button
                type="button"
                onClick={handleSaveSettings}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white"
              >
                Save Settings
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
