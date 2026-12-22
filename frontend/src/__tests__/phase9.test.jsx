import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { stripForSpeech, pickPreferredVoice, detectSpeechLang } from '../utils/speech';
import { RecommendationsSection } from '../components/RecommendationsSection';

vi.mock('../api/client', () => ({
  apiRequest: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    token: 'test-token',
    user: { id: 'u1', email: 'test@example.com' },
    profile: { city: 'Bengaluru', diet: 'veg', allergens: [] },
    isAuthenticated: true,
    logout: vi.fn(),
  }),
}));

import { apiRequest } from '../api/client';

function renderWithRouter(ui) {
  return render(<MemoryRouter>{ui}</MemoryRouter>);
}

describe('Phase 9 speech helpers', () => {
  it('strips markdown, JSON payloads, URLs, UUIDs and formats INR for natural speech', () => {
    const raw =
      '**Masala Dosa** (`D0001`) costs ₹240! {"tool":"search_restaurants","limit":5} See https://example.com and id 123e4567-e89b-12d3-a456-426614174000 ```json\n{"a":1}\n```';
    const clean = stripForSpeech(raw);
    expect(clean).toContain('Masala Dosa');
    expect(clean).toContain('240 rupees');
    expect(clean).not.toContain('**');
    expect(clean).not.toContain('```');
    expect(clean).not.toContain('https://');
    expect(clean).not.toContain('search_restaurants');
    expect(clean).not.toContain('123e4567-e89b-12d3-a456-426614174000');
  });

  it('picks Indian English or Hindi voices with graceful fallback', () => {
    const voices = [
      { name: 'US', lang: 'en-US' },
      { name: 'IN-EN', lang: 'en-IN' },
      { name: 'IN-HI', lang: 'hi-IN' },
    ];
    expect(pickPreferredVoice(voices, 'en-IN')?.name).toBe('IN-EN');
    expect(pickPreferredVoice(voices, 'hi-IN')?.name).toBe('IN-HI');
    expect(detectSpeechLang('नमस्ते कैसे हो', 'en-IN')).toBe('hi-IN');
    expect(detectSpeechLang('Mujhe veg khana chahiye', 'en-IN')).toBe('en-IN');
  });
});

describe('RecommendationsSection', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders live time period and Open-Meteo CC-BY 4.0 attribution when weather is present', async () => {
    apiRequest.mockResolvedValueOnce({
      time: {
        city: 'Bengaluru',
        local_time: '19:30',
        period_id: 'dinner',
        period_label: 'Dinner',
        hours: '7 PM – 11 PM',
        tagline: 'Comforting curries and dinner specials',
        dishes: [
          {
            id: 'D0001',
            name: 'Paneer Tikka',
            price: 250,
            veg_type: 'veg',
            jain_friendly: false,
            restaurant_id: 'R001',
            restaurant_name: 'Spice House',
            eta_minutes: 25,
          },
        ],
      },
      weather: {
        city: 'Bengaluru',
        fallback_used: false,
        weather: {
          temperature_c: 21.5,
          condition: 'Rain / Showers',
          bucket: 'rainy',
        },
        label: 'Rainy & Cosy',
        tagline: 'Warm classics',
        dishes: [],
      },
    });

    renderWithRouter(<RecommendationsSection />);

    await waitFor(() => {
      expect(screen.getByText(/Dinner · 19:30/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/21\.5°C Rain \/ Showers/i)).toBeInTheDocument();
    expect(screen.getByText(/Weather by Open-Meteo/i)).toBeInTheDocument();
    expect(screen.getByText('Paneer Tikka')).toBeInTheDocument();
  });
});
