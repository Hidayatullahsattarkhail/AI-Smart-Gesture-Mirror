import {
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudMoon,
  CloudRain,
  CloudSnow,
  CloudSun,
  Cloudy,
  Droplets,
  Moon,
  Sun,
  Thermometer,
  Wind,
} from 'lucide-react'
import { useMirror } from '../../store'
import { Placeholder } from './Placeholder'

function iconFor(code?: string) {
  const c = (code || '').toLowerCase()
  const night = c.endsWith('n')
  const k = c.slice(0, 2)
  if (k === '01') return night ? Moon : Sun
  if (k === '02') return night ? CloudMoon : CloudSun
  if (k === '03') return Cloud
  if (k === '04') return Cloudy
  if (k === '09') return CloudDrizzle
  if (k === '10') return CloudRain
  if (k === '11') return CloudLightning
  if (k === '13') return CloudSnow
  if (k === '50') return CloudFog
  return CloudSun
}

export function WeatherWidget() {
  const weather = useMirror((s) => s.weather)
  if (!weather) return <Placeholder label="Weather" text="Waiting for weather…" />
  if (weather.error || weather.temp === '--' || weather.temp === undefined) {
    return <Placeholder label="Weather" text={weather.error || 'Add your OpenWeatherMap key in config.json'} />
  }
  const Icon = iconFor(weather.icon)
  const unit = weather.unit || '°'
  const condition = weather.condition || weather.description || ''
  return (
    <div className="flex h-full flex-col justify-between">
      <div className="flex items-start justify-between">
        <span className="widget-label">Weather</span>
        <span style={{ fontSize: '9cqh', color: 'var(--muted)' }}>{weather.city}</span>
      </div>
      <div className="flex items-center" style={{ gap: '4cqw' }}>
        <Icon style={{ width: '36cqh', height: '36cqh', color: 'var(--accent)', strokeWidth: 1.4 }} />
        <div className="flex flex-col">
          <span style={{ fontSize: '38cqh', lineHeight: 1, fontWeight: 200, letterSpacing: '-0.02em' }}>
            {Math.round(Number(weather.temp))}
            <span style={{ fontSize: '0.5em', verticalAlign: 'top', color: 'var(--muted)' }}>{unit}</span>
          </span>
          <span style={{ fontSize: '11cqh', color: 'var(--muted)', marginTop: '2cqh' }}>{condition}</span>
        </div>
      </div>
      <div className="flex items-center" style={{ gap: '5cqw', fontSize: '9cqh', color: 'var(--faint)' }}>
        {weather.feels_like !== undefined && (
          <span className="flex items-center" style={{ gap: '1.2cqw' }}>
            <Thermometer style={{ width: '10cqh', height: '10cqh' }} />
            Feels {Math.round(weather.feels_like)}
            {unit}
          </span>
        )}
        {weather.humidity !== undefined && (
          <span className="flex items-center" style={{ gap: '1.2cqw' }}>
            <Droplets style={{ width: '10cqh', height: '10cqh' }} />
            {weather.humidity}%
          </span>
        )}
        {weather.wind_kph !== undefined && (
          <span className="flex items-center" style={{ gap: '1.2cqw' }}>
            <Wind style={{ width: '10cqh', height: '10cqh' }} />
            {Math.round(weather.wind_kph)} km/h
          </span>
        )}
      </div>
    </div>
  )
}
