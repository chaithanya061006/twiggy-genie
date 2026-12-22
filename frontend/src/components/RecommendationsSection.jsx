import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Clock,
  CloudRain,
  Sun,
  Snowflake,
  CloudSun,
  MapPin,
  RefreshCw,
  AlertCircle,
  ExternalLink,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { CITIES, formatINR } from '../utils/constants';
import { DishImage } from './DishImage';

function WeatherIcon({ bucket, className = 'h-4 w-4' }) {
  if (bucket === 'rainy') return <CloudRain className={`${className} text-sky-600`} />;
  if (bucket === 'hot') return <Sun className={`${className} text-amber-500`} />;
  if (bucket === 'cold') return <Snowflake className={`${className} text-indigo-500`} />;
  return <CloudSun className={`${className} text-orange-500`} />;
}

export function RecommendationsSection({ compact = false, onAskGenie = null }) {
  const { token, profile } = useAuth();
  const [city, setCity] = useState(profile?.city || 'Bengaluru');
  const [coords, setCoords] = useState(null);
  const [locError, setLocError] = useState('');
  const [data, setData] = useState(null);
  const [activeTab, setActiveTab] = useState('time'); // 'time' | 'weather'
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (profile?.city) setCity(profile.city);
  }, [profile?.city]);

  const loadRecommendations = useCallback(
    async (signal) => {
      setLoading(true);
      setError('');
      try {
        const tzOffset = -new Date().getTimezoneOffset();
        const qs = new URLSearchParams({
          tz_offset_minutes: String(tzOffset),
          limit: compact ? '4' : '6',
        });
        if (city) qs.set('city', city);
        if (coords) {
          qs.set('lat', String(coords.lat));
          qs.set('lng', String(coords.lng));
        }
        const res = await apiRequest(`/recommendations/combined?${qs.toString()}`, {
          token,
          signal,
        });
        setData(res);
      } catch (err) {
        if (err?.name !== 'AbortError') {
          setError(err.message || 'Could not load recommendations.');
        }
      } finally {
        setLoading(false);
      }
    },
    [token, city, coords, compact]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadRecommendations(controller.signal);
    return () => controller.abort();
  }, [loadRecommendations]);

  const requestLocation = () => {
    setLocError('');
    if (!navigator.geolocation) {
      setLocError('Browser location is unavailable. Using city weather instead.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({
          lat: Number(pos.coords.latitude.toFixed(2)),
          lng: Number(pos.coords.longitude.toFixed(2)),
        });
        setActiveTab('weather');
      },
      () => {
        setLocError('Location permission denied. Showing city-based recommendations.');
      },
      { timeout: 6000, maximumAge: 600000 }
    );
  };

  const activeBlock = activeTab === 'weather' ? data?.weather : data?.time;
  const dishes = activeBlock?.dishes || [];
  const weatherInfo = data?.weather?.weather;

  return (
    <section
      className={
        compact
          ? 'rounded-2xl border border-stone-200 bg-white p-3.5 shadow-xs'
          : 'rounded-3xl border border-stone-200 bg-white p-5 shadow-xs sm:p-7'
      }
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2
              className={
                compact
                  ? 'text-sm font-extrabold text-stone-900'
                  : 'text-xl font-extrabold tracking-tight text-stone-900 sm:text-2xl'
              }
            >
              Picked for Right Now
            </h2>
            {data?.time && (
              <span className="inline-flex items-center gap-1 rounded-full bg-orange-50 px-2.5 py-0.5 text-[11px] font-bold text-orange-700">
                <Clock className="h-3 w-3" />
                {data.time.period_label} · {data.time.local_time}
              </span>
            )}
            {weatherInfo && (
              <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2.5 py-0.5 text-[11px] font-bold text-sky-800">
                <WeatherIcon bucket={weatherInfo.bucket} className="h-3.5 w-3.5" />
                {weatherInfo.temperature_c != null ? `${weatherInfo.temperature_c}°C ` : ''}
                {weatherInfo.condition}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-stone-500">
            {activeBlock?.tagline || 'Fresh suggestions tailored to your time of day, weather, diet & allergens.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!profile?.city && (
            <select
              value={city}
              onChange={(e) => {
                setCity(e.target.value);
                setCoords(null);
              }}
              aria-label="Recommendation city"
              className="rounded-xl border border-stone-200 bg-stone-50 px-2.5 py-1.5 text-xs font-medium text-stone-700"
            >
              {CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          )}
          <div className="inline-flex rounded-xl border border-stone-200 bg-stone-50 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab('time')}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold transition ${
                activeTab === 'time' ? 'bg-white text-orange-700 shadow-xs' : 'text-stone-600'
              }`}
            >
              <Clock className="h-3.5 w-3.5" />
              Time
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('weather')}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold transition ${
                activeTab === 'weather' ? 'bg-white text-sky-700 shadow-xs' : 'text-stone-600'
              }`}
            >
              <WeatherIcon bucket={weatherInfo?.bucket} className="h-3.5 w-3.5" />
              Weather
            </button>
          </div>
          {!compact && (
            <button
              type="button"
              onClick={requestLocation}
              className="inline-flex items-center gap-1 rounded-xl border border-stone-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-stone-700 hover:border-orange-300 hover:text-orange-700"
            >
              <MapPin className="h-3.5 w-3.5" />
              Use my location
            </button>
          )}
          <button
            type="button"
            onClick={() => loadRecommendations()}
            aria-label="Refresh recommendations"
            className="rounded-xl border border-stone-200 p-1.5 text-stone-500 hover:bg-stone-50 hover:text-stone-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {locError && (
        <p className="mt-2 inline-flex items-center gap-1.5 text-xs text-amber-700">
          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
          {locError}
        </p>
      )}

      {data?.weather?.fallback_used && activeTab === 'weather' && (
        <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Live weather is temporarily unavailable for {city}. Showing time-based{' '}
          <strong>{data?.time?.period_label}</strong> picks instead — we never invent weather data.
        </div>
      )}

      {error && (
        <p className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {error}
        </p>
      )}

      {loading ? (
        <div className={`mt-4 grid gap-3 ${compact ? 'grid-cols-2' : 'sm:grid-cols-2 lg:grid-cols-3'}`}>
          {[1, 2, 3, compact ? 4 : 6].slice(0, compact ? 4 : 6).map((n) => (
            <div key={n} className="h-24 animate-pulse rounded-2xl bg-stone-100" />
          ))}
        </div>
      ) : dishes.length === 0 ? (
        <p className="mt-4 py-6 text-center text-xs text-stone-500">
          No eligible dishes matched your active dietary/allergen filters in {city}.
        </p>
      ) : (
        <div className={`mt-4 grid gap-3 ${compact ? 'grid-cols-1 sm:grid-cols-2' : 'sm:grid-cols-2 lg:grid-cols-3'}`}>
          {dishes.map((d) => {
            const inner = (
              <div className="flex items-center gap-3 rounded-2xl border border-stone-200 bg-stone-50/60 p-2.5 transition hover:border-orange-300 hover:bg-white">
                <DishImage
                  name={d.name}
                  vegType={d.veg_type}
                  jainFriendly={Boolean(d.jain_friendly)}
                  className={compact ? 'h-12 w-12 shrink-0' : 'h-16 w-16 shrink-0'}
                  roundedClass="rounded-xl"
                />
                <div className="min-w-0 flex-1 text-left">
                  <p className="truncate text-xs font-bold text-stone-900 sm:text-sm">{d.name}</p>
                  <p className="truncate text-[11px] text-stone-500">{d.restaurant_name}</p>
                  <div className="mt-1 flex items-center gap-2 text-[11px]">
                    <span className="font-extrabold text-orange-700">{formatINR(d.price)}</span>
                    <span className="font-mono text-stone-400">{d.id}</span>
                    {d.eta_minutes != null && (
                      <span className="text-stone-500">~{d.eta_minutes}m</span>
                    )}
                  </div>
                </div>
              </div>
            );
            if (onAskGenie) {
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => onAskGenie(`Tell me about ${d.name} (${d.id}) from ${d.restaurant_name}`)}
                  className="w-full"
                >
                  {inner}
                </button>
              );
            }
            return (
              <Link key={d.id} to={`/restaurants/${d.restaurant_id}`}>
                {inner}
              </Link>
            );
          })}
        </div>
      )}

      {/* Honest attribution footer */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-stone-100 pt-2.5 text-[11px] text-stone-500">
        <span>
          Filtered by your diet &amp; allergens · {data?.time?.hours || 'Local time'}
        </span>
        {weatherInfo && (
          <a
            href={weatherInfo.source === 'wttr.in' ? 'https://wttr.in/' : 'https://open-meteo.com/'}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 hover:text-stone-700"
          >
            {weatherInfo.attribution || 'Weather by Open-Meteo (CC-BY 4.0)'}
            <ExternalLink className="h-3 w-3" />
          </a>
        )}
      </div>
    </section>
  );
}
