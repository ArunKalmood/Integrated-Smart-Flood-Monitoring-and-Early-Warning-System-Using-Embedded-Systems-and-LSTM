/**
 * sensorMonitorStale.test.js
 *
 * Tests that SensorMonitor renders '—' when sensor.is_offline is true and
 * renders the actual reading when sensor.is_offline is false.
 *
 * Covers:
 *   1. is_offline=false  → reading value is rendered
 *   2. is_offline=true   → '—' is rendered (reading hidden)
 *   3. is_offline=true with missing current_value → '—' rendered without crash
 *
 * The sensorAPI is mocked so no network calls are made.
 */
import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

// ── Dependency mocks ──────────────────────────────────────────────────────────

jest.mock('../../services/api', () => ({
  sensorAPI: {
    getAll: jest.fn(),
    getHistory: jest.fn().mockResolvedValue({ data: [] }),
  },
}));

jest.mock('../../context/AuthContext', () => ({
  useAuth: () => ({ can: () => false, user: { full_name: 'Tester' } }),
}));

jest.mock('../../context/LanguageContext', () => ({
  useLanguage: () => ({
    t: (key, vars) => {
      const map = {
        sensors_title: 'Sensors',
        sensors_subtitle: 'Sensor Monitor',
        sensors_online_count: `${vars?.count ?? 0} online`,
        sensors_offline_count: `${vars?.count ?? 0} offline`,
        sensors_none: 'No sensors',
        sensors_none_hint: 'Register a sensor first.',
        sensors_select_hint: 'Select a sensor',
        sensors_never_seen: 'Never',
        sensors_low_battery: 'Low Battery',
        sensors_total: 'Total',
        sensor_status_online: 'Online',
        sensor_status_offline: 'Offline',
      };
      return map[key] ?? key;
    },
  }),
}));

// Silence framer-motion warnings in tests
jest.mock('framer-motion', () => ({
  motion: {
    button: ({ children, ...props }) => <button {...props}>{children}</button>,
    section: ({ children, ...props }) => <section {...props}>{children}</section>,
  },
}));

import SensorMonitor from '../dashboard/SensorMonitor';
import { sensorAPI } from '../../services/api';

// ── Helpers ───────────────────────────────────────────────────────────────────

function makeSensor(overrides = {}) {
  return {
    id: 1,
    sensor_id: 'SN-001',
    name: 'River Gauge 1',
    type: 'water_level',
    unit: 'm',
    location: 'Test Location',
    status: 'online',
    battery_level: 80,
    last_seen: new Date().toISOString(),
    current_value: 3.5,
    is_stale: false,
    is_offline: false,
    ...overrides,
  };
}

function renderMonitor() {
  return render(
    <MemoryRouter>
      <SensorMonitor />
    </MemoryRouter>
  );
}

// ── Tests ─────────────────────────────────────────────────────────────────────

describe('SensorMonitor — is_offline stale display', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test('renders reading value when is_offline is false', async () => {
    sensorAPI.getAll.mockResolvedValue({
      data: [makeSensor({ is_offline: false, current_value: 3.5 })],
    });

    renderMonitor();

    // The formatted reading "3.5" should appear in the sensor card
    await waitFor(() => {
      expect(screen.getByText(/3\.5/)).toBeInTheDocument();
    });

    // '—' should NOT appear as the value placeholder
    const dashes = screen.queryAllByText('—');
    // There may be dashes in other cells (battery etc.), but the reading
    // value should be '3.5', not '—'. We verify the value text is present.
    expect(screen.getByText(/3\.5/)).toBeInTheDocument();
  });

  test('renders — when is_offline is true (reading hidden)', async () => {
    sensorAPI.getAll.mockResolvedValue({
      data: [makeSensor({ is_offline: true, current_value: 3.5 })],
    });

    renderMonitor();

    await waitFor(() => {
      // The sensor card heading should appear
      expect(screen.getByText('River Gauge 1')).toBeInTheDocument();
    });

    // The numeric reading must NOT be shown
    expect(screen.queryByText(/3\.5/)).not.toBeInTheDocument();

    // At least one '—' placeholder must be present (the reading cell)
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(1);
  });

  test('renders — without crash when is_offline is true and current_value is null', async () => {
    sensorAPI.getAll.mockResolvedValue({
      data: [makeSensor({ is_offline: true, current_value: null })],
    });

    renderMonitor();

    await waitFor(() => {
      expect(screen.getByText('River Gauge 1')).toBeInTheDocument();
    });

    // Should not throw and must show placeholder
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(1);
  });

  test('is_stale field is irrelevant to display when is_offline is false', async () => {
    // is_stale=true but is_offline=false: reading must still show (is_stale is for ML only)
    sensorAPI.getAll.mockResolvedValue({
      data: [makeSensor({ is_offline: false, is_stale: true, current_value: 7.2 })],
    });

    renderMonitor();

    await waitFor(() => {
      expect(screen.getByText(/7\.2/)).toBeInTheDocument();
    });
  });
});
