import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import EmergencySMSCenter from '../dashboard/EmergencySMSCenter';
import { emergencySmsAPI } from '../../services/api';

jest.mock('../../services/api', () => ({
  emergencySmsAPI: {
    getStatus: jest.fn().mockResolvedValue({
      data: {
        master_enabled: true,
        sending_mode: 'manual',
        connection_status: { status: 'connected', provider: 'mock' },
        severity_radius_configuration: { LOW: 1, MEDIUM: 3, HIGH: 5, CRITICAL: 10 },
        total_sms_sent: 5,
        total_sms_failed: 0,
        total_sms_pending: 0,
      },
    }),
    getTemplates: jest.fn().mockResolvedValue({
      data: [
        {
          template_id: 'TPL-01',
          template_name: 'Test Alert',
          severity: 'HIGH',
          message_content: 'Test alert message for {location}',
        },
      ],
    }),
    getHistory: jest.fn().mockResolvedValue({ data: { items: [] } }),
    getAuditLogs: jest.fn().mockResolvedValue({ data: [] }),
    getAvailableAreas: jest.fn().mockResolvedValue({
      data: {
        presets: [{ id: 'adyar-basin', name: 'Adyar River Basin', city: 'Chennai', latitude: 13.0012, longitude: 80.2565, default_radius: 4.0 }],
        sensors: [{ id: 'sensor-1', name: 'River Basin Station 1', city: 'Basin', latitude: 13.0827, longitude: 80.2707, default_radius: 3.0, category: 'Telemetry Sensor' }],
        user_cities: [{ id: 'city-bidar', name: 'Bidar', city: 'Bidar', latitude: 17.9104, longitude: 77.5199, default_radius: 5.0, category: 'Citizen Community', registered_users: 2 }],
        all_areas: [
          { id: 'adyar-basin', name: 'Adyar River Basin', city: 'Chennai', latitude: 13.0012, longitude: 80.2565, default_radius: 4.0 },
          { id: 'sensor-1', name: 'River Basin Station 1', city: 'Basin', latitude: 13.0827, longitude: 80.2707, default_radius: 3.0, category: 'Telemetry Sensor' },
          { id: 'city-bidar', name: 'Bidar', city: 'Bidar', latitude: 17.9104, longitude: 77.5199, default_radius: 5.0, category: 'Citizen Community', registered_users: 2 },
        ],
      },
    }),
    calculateRecipients: jest.fn().mockResolvedValue({
      data: {
        total_eligible: 3,
        affected_registered: 0,
        nearby_registered: 2,
        area_matched_registered: 1,
        opted_out_count: 0,
        invalid_phone_count: 0,
        recipients: [
          { user_id: 2, full_name: 'Arun', phone: '9876543210', city: 'Bidar', distance_km: 1.2, match_reason: 'area_name' },
        ],
      },
    }),
    searchArea: jest.fn().mockResolvedValue({
      data: [
        { name: 'Bidar', display_name: 'Bidar District Flood Plain', latitude: 17.9104, longitude: 77.5199, category: 'Monitoring Zone' },
      ],
    }),
    reverseGeocode: jest.fn().mockResolvedValue({
      data: { area_name: 'Adyar, Chennai' },
    }),
    previewBroadcast: jest.fn().mockResolvedValue({
      data: {
        event_id: 'EMG-PREVIEW-123',
        severity: 'HIGH',
        location_name: 'Adyar River Basin Lowlands',
        target_area: 'Adyar',
        radius_km: 5.0,
        total_eligible_recipients: 3,
        estimated_cost: 0.75,
        preview_message: 'EMERGENCY ALERT: HIGH flood risk in effect.',
        segments: 1,
        char_count: 42,
        recipients: [
          { full_name: 'Arun', phone: '9876543210', city: 'Bidar', distance_km: 1.2, match_reason: 'area_name' },
        ],
      },
    }),
    broadcast: jest.fn().mockResolvedValue({
      data: { success: true, message: 'Broadcast Initiated' },
    }),
    getRegisteredUsers: jest.fn().mockResolvedValue({
      data: {
        total: 2,
        total_registered: 2,
        total_with_phone: 2,
        total_with_location: 2,
        cities: ['Bidar', 'Chennai'],
        users: [
          { id: 1, full_name: 'Arun Kumar', email: 'arun@example.com', phone: '9876543210', location: 'Bidar, Karnataka', city: 'Bidar', state: 'Karnataka', has_valid_phone: true, notification_enabled: true },
          { id: 2, full_name: 'Priya Sharma', email: 'priya@example.com', phone: '9123456789', location: 'Chennai, Tamil Nadu', city: 'Chennai', state: 'Tamil Nadu', has_valid_phone: true, notification_enabled: true },
        ],
      },
    }),
  },
}));

describe('EmergencySMSCenter Location & Area Targeting', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test('renders current location button and area inputs', async () => {
    render(<EmergencySMSCenter />);

    expect(await screen.findByText(/Use My Current Location/i)).toBeInTheDocument();
    expect(screen.getByText(/Option A: Select Monitored Flood Zone or Area/i)).toBeInTheDocument();
    expect(screen.getByText(/Option B: Type Area \/ City \/ Neighborhood Name/i)).toBeInTheDocument();
  });

  test('can select an area using quick select chips', async () => {
    render(<EmergencySMSCenter />);
    await screen.findByText(/Use My Current Location/i);

    const chip = screen.getByRole('button', { name: /^Bidar$/i });
    fireEvent.click(chip);

    await waitFor(() => {
      const input = screen.getByPlaceholderText(/Type area \(e\.g\. Bidar, Velachery, Basaweswar, Adyar\)\.\.\./i);
      expect(input.value).toMatch(/Bidar/i);
    });
  });

  test('can type an area name and triggers search and pin', async () => {
    render(<EmergencySMSCenter />);
    await screen.findByText(/Use My Current Location/i);

    const input = screen.getByPlaceholderText(/Type area \(e\.g\. Bidar, Velachery, Basaweswar, Adyar\)\.\.\./i);
    fireEvent.change(input, { target: { value: 'Bidar' } });

    expect(input.value).toBe('Bidar');
    expect(screen.getByRole('button', { name: /Pin Coordinates/i })).toBeInTheDocument();
  });

  test('fetches current location via navigator.geolocation', async () => {
    const mockGeolocation = {
      getCurrentPosition: jest.fn().mockImplementationOnce((success) =>
        Promise.resolve(
          success({
            coords: {
              latitude: 13.0827,
              longitude: 80.2707,
            },
          })
        )
      ),
    };
    global.navigator.geolocation = mockGeolocation;

    render(<EmergencySMSCenter />);
    const locBtn = await screen.findByRole('button', { name: /Use My Current Location/i });
    fireEvent.click(locBtn);

    expect(mockGeolocation.getCurrentPosition).toHaveBeenCalled();
  });

  test('renders target recipient scope options in composer', async () => {
    render(<EmergencySMSCenter />);
    await screen.findByText(/Use My Current Location/i);

    expect(screen.getByRole('button', { name: /By Selected \/ Typed Area/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Flood Risk Radius \(GPS\)/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /All Registered Users/i })).toBeInTheDocument();
  });

  test('renders Registered Users management tab with stats and table', async () => {
    emergencySmsAPI.getRegisteredUsers.mockResolvedValue({
      data: {
        total: 2,
        total_registered: 2,
        total_with_phone: 2,
        total_with_location: 2,
        cities: ['Bidar', 'Chennai'],
        users: [
          { id: 1, full_name: 'Arun Kumar', email: 'arun@example.com', phone: '9876543210', location: 'Bidar, Karnataka', city: 'Bidar', state: 'Karnataka', has_valid_phone: true, notification_enabled: true },
          { id: 2, full_name: 'Priya Sharma', email: 'priya@example.com', phone: '9123456789', location: 'Chennai, Tamil Nadu', city: 'Chennai', state: 'Tamil Nadu', has_valid_phone: true, notification_enabled: true },
        ],
      },
    });

    render(<EmergencySMSCenter />);
    const usersTab = await screen.findByRole('button', { name: /Registered Users & Audience/i });
    fireEvent.click(usersTab);

    expect(await screen.findByText(/Total Registered Citizens/i)).toBeInTheDocument();
    expect(screen.getByText(/Valid Mobile Numbers/i)).toBeInTheDocument();
    expect(screen.getByText(/Saved Locations in DB/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Search citizens by name, mobile number, or location\.\.\./i)).toBeInTheDocument();
    expect(await screen.findByText(/Arun Kumar/i)).toBeInTheDocument();
    expect(screen.getByText(/Priya Sharma/i)).toBeInTheDocument();
  });
});
