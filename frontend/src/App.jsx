import React from 'react';

const MILESTONES = [
  { day: 'Day 1', title: 'Core Engine & Durable Models', status: 'Completed' },
  { day: 'Day 2', title: 'Enterprise APIs, Outbox & WebSockets', status: 'Planned' },
  { day: 'Day 3', title: 'Live Triage Cockpit & Benchmarks', status: 'Planned' },
];

export default function App() {
  return (
    <main className="shell">
      <header className="hero">
        <span className="badge">HitlDesk v0.1.0 · Day 1 Scaffold</span>
        <h1>Durable Human-in-the-Loop Approval Cockpit</h1>
        <p>
          Risk-routed approvals, separation-of-duties quorum tracking, redacted payload diffs,
          and HMAC-SHA256 signed resume callbacks for autonomous agents.
        </p>
      </header>

      <section className="grid" aria-label="Sprint roadmap">
        {MILESTONES.map((item) => (
          <article key={item.day} className="card">
            <span className={`pill ${item.status.toLowerCase()}`}>{item.day}</span>
            <h2>{item.title}</h2>
            <p className="muted">{item.status}</p>
          </article>
        ))}
      </section>
    </main>
  );
}
