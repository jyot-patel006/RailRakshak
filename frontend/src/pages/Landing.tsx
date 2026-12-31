import { CloudOff, Cpu, KeyRound, MapPinned, Nfc, RadioTower, ScrollText, ShieldAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Logo, useTheme } from '../components/Layout'
import { Legend, TrainRake, type WagonLite } from '../components/TrainRake'

const CARGO = ['Electronics', 'Auto parts', 'Textiles', 'Pharma', 'Garments', 'Tyres', 'FMCG', 'Copper coils']

function demoRake(tampered: boolean): WagonLite[] {
  return Array.from({ length: 9 }, (_, i) => ({
    id: i + 1,
    number: `3104 19 ${String(41200 + i * 37)}`,
    position: i + 1,
    wagon_type: 'BCN',
    cargo: CARGO[i % CARGO.length],
    status: { code: i === 5 && tampered ? 'TAMPERED' : i === 2 ? 'LOW_BATTERY' : 'INTACT', label: '' },
    seal: { serial: `RR-ES-${i}` },
    device: { battery_pct: 90, online: true },
  }))
}

export default function Landing() {
  useTheme()
  const [tampered, setTampered] = useState(false)
  useEffect(() => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const t = setTimeout(() => setTampered(true), reduce ? 0 : 2200)
    return () => clearTimeout(t)
  }, [])
  return (
    <div className="min-h-full">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
        <Logo />
        <nav className="flex items-center gap-4 text-sm font-semibold">
          <a href="#how" className="ink-2 hover:underline">How it works</a>
          <a href="#layers" className="ink-2 hidden hover:underline sm:inline">Security layers</a>
          <Link to="/login" className="rounded-lg bg-electric px-3.5 py-2 text-white hover:bg-blue-700">Sign in to the console</Link>
        </nav>
      </header>

      <section className="mx-auto max-w-6xl px-5 pt-10 pb-14">
        <h1 className="max-w-[17ch] text-[56px] leading-[1.02] font-bold sm:text-[72px]">Know the moment a wagon seal is broken.</h1>
        <p className="ink-2 mt-5 max-w-[62ch] text-lg">
          RailRakshak is a reusable electronic seal for freight wagons, parcel vans and containers. It watches the door,
          the seal cable and its own casing. It raises an alarm on the train and in the divisional control room, and it
          keeps signed records when the network drops.
        </p>
        <p className="mt-2 font-display text-xl text-teal">Smart Seals. Secure Cargo. Safer Railways.</p>

        <div className="surface mt-10 rounded-2xl p-5">
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-xl font-semibold">Rake CONT-58701, Kota to Ratlam section</h2>
            <span className="ink-3 text-sm">Illustration with synthetic data</span>
          </div>
          <TrainRake wagons={demoRake(tampered)} gatewayOnline number="CONT-58701" />
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <Legend />
            <p role="status" className={`text-sm font-semibold ${tampered ? 'text-danger' : 'ink-3'}`}>
              {tampered ? 'Wagon 6: seal cable cut 4.2 km from Ramganj Mandi. Guard and RPF Kota notified.' : 'All seals reporting.'}
            </p>
          </div>
        </div>
      </section>

      <section id="how" className="border-y line bg-[var(--surface)]">
        <div className="mx-auto grid max-w-6xl gap-8 px-5 py-12 md:grid-cols-4">
          <h2 className="text-[34px] font-bold md:col-span-1">How a seal reaches the control room</h2>
          {[
            [Cpu, 'Seal on every wagon', 'An ESP32 node checks a conductive cable loop, a door reed switch, an enclosure switch and an accelerometer. A passive NFC tag gives it an identity that can be authenticated.'],
            [RadioTower, 'One gateway per train', 'Seals report over LoRa to a gateway on the locomotive or brake van. It has GNSS and 4G, and a buzzer and display for the Guard.'],
            [CloudOff, 'Works through outages', 'Every event is written to flash before it is sent. In tunnels and remote sections the Guard is still alarmed locally, and the backlog is synchronised once the network returns.'],
          ].map(([Icon, title, body]) => {
            const I = Icon as typeof Cpu
            return (
              <div key={title as string}>
                <I className="text-electric" size={26} aria-hidden />
                <h3 className="mt-2 text-xl font-semibold">{title as string}</h3>
                <p className="ink-2 mt-1 text-[15px]">{body as string}</p>
              </div>
            )
          })}
        </div>
      </section>

      <section id="layers" className="mx-auto max-w-6xl px-5 py-12">
        <h2 className="text-[34px] font-bold">Six layers, each checking the others</h2>
        <div className="mt-6 grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
          {[
            [KeyRound, 'Electronic identity', 'Each seal is bound to one wagon by a signed installation record. Its messages are signed with a per-device key, so a counterfeit seal fails verification.'],
            [ShieldAlert, 'Physical tamper detection', 'Cable continuity, door opening, casing opening and forced removal. Once tripped, a tamper flag stays set, survives a restart and can only be cleared by inspection.'],
            [MapPinned, 'Location intelligence', 'Station geofences decide whether an opening was permitted. Every location carries its source and accuracy, and falls back to the last known position when GNSS is lost.'],
            [ScrollText, 'Tamper-evident history', 'Events and audit records are hash-chained and append-only. Reusing a seal never erases what happened to it.'],
            [Nfc, 'Checkpoint verification', 'Portals and RPF phones authenticate seal tags at yards and interchanges. The system tells a missing seal apart from a missed read or a faulty reader.'],
            [Cpu, 'Rules first, models later', 'Ordinary running vibration is not treated as theft. An anomaly model runs alongside the rules as an experiment until labelled field data exists.'],
          ].map(([Icon, title, body]) => {
            const I = Icon as typeof Cpu
            return (
              <div key={title as string} className="flex gap-3">
                <I className="mt-1 shrink-0 text-teal" size={22} aria-hidden />
                <div>
                  <h3 className="text-lg font-semibold">{title as string}</h3>
                  <p className="ink-2 text-[15px]">{body as string}</p>
                </div>
              </div>
            )
          })}
        </div>
        <div className="mt-10 rounded-xl border border-dashed border-amber-500/60 p-4 text-sm">
          <strong>Prototype status.</strong> This console runs on synthetic railway data and a virtual IoT simulator, and every simulated record
          is labelled as such. SMS and e-mail delivery are simulated. Battery life, range and detection figures in the documentation are design targets,
          not field measurements.
        </div>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link to="/login" className="rounded-lg bg-electric px-4 py-2.5 font-semibold text-white hover:bg-blue-700">Sign in to the console</Link>
          <Link to="/officer" className="rounded-lg border line px-4 py-2.5 font-semibold hover:bg-[var(--surface)]">Open the RPF officer app</Link>
        </div>
      </section>
      <footer className="ink-3 mx-auto max-w-6xl px-5 pb-8 text-sm">RailRakshak prototype. Not an Indian Railways system; synthetic data only.</footer>
    </div>
  )
}
