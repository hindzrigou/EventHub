import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck, Clock, QrCode, RefreshCcw, ArrowRight } from 'lucide-react';
import { EventItem, EventListResponse } from '../types';
import { apiRequest } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { EventCard } from '../components/EventCard';

const CITIES = ['Rabat', 'Casablanca', 'Marrakech', 'Tanger', 'Fès'];
const CATS = ['concert', 'tech', 'conference', 'atelier', 'sport'];

export const HomePage: React.FC = () => {
  const { t, locale } = useI18n();
  const [featured, setFeatured] = useState<EventItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    apiRequest<EventListResponse>('/api/v1/events?featured=true&page_size=4')
      .then((res) => setFeatured(res.items))
      .catch(() => setFeatured([]))
      .finally(() => setLoading(false));
  }, []);

  const trusts = [
    { icon: ShieldCheck, title: t.trust.stock, desc: t.trust.stockDesc },
    { icon: Clock, title: t.trust.ttl, desc: t.trust.ttlDesc },
    { icon: QrCode, title: t.trust.pdf, desc: t.trust.pdfDesc },
    { icon: RefreshCcw, title: t.trust.refund, desc: t.trust.refundDesc },
  ];

  return (
    <div>
      <section className="relative isolate overflow-hidden text-white">
        <div className="absolute inset-0 -z-10" aria-hidden="true">
          <img
            src="/images/home-hero-laser.png"
            alt=""
            className="h-full w-full object-cover object-center"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-black/80 via-black/60 to-black/25" />
          <div className="absolute inset-0 bg-black/10" />
        </div>
        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 lg:py-28">
          <div className="max-w-2xl">
            <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight leading-[1.08] mb-6">
              {t.hero.title}
            </h1>
            <p className="text-base sm:text-lg text-bluebadge/95 leading-relaxed mb-8 max-w-xl">
              {t.hero.subtitle}
            </p>
            <div className="flex flex-wrap gap-3">
              <Link
                to="/events"
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-white text-ocean font-bold text-sm shadow-lg hover:bg-bluebadge transition"
              >
                {t.hero.ctaExplore}
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                to="/organizer"
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-white/10 border border-white/25 text-white font-semibold text-sm hover:bg-white/20 transition"
              >
                {t.hero.ctaOrganizer}
              </Link>
            </div>
          </div>

          {/* Quick city & category pills */}
          <div className="mt-12 flex flex-wrap gap-2">
            {CITIES.map((city) => (
              <Link
                key={city}
                to={`/events?city=${encodeURIComponent(city)}`}
                className="px-3.5 py-1.5 rounded-full bg-white/10 hover:bg-white/20 border border-white/15 text-xs font-medium text-white transition"
              >
                {city}
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Trust Badges */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 -mt-8 relative z-10">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {trusts.map((item) => (
            <div
              key={item.title}
              className="bg-white rounded-2xl border border-bluebadge p-5 shadow-card flex items-start gap-3.5"
            >
              <div className="w-10 h-10 rounded-xl bg-bluebadge text-ocean flex items-center justify-center shrink-0">
                <item.icon className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[#172A3A]">{item.title}</h3>
                <p className="text-xs text-[#526879] mt-1 leading-relaxed">{item.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Featured Events */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 mt-16">
        <div className="flex flex-wrap items-end justify-between gap-4 mb-8">
          <div>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[#172A3A]">
              {locale === 'fr' ? 'Événements à la une' : 'Featured Events'}
            </h2>
            <p className="text-sm text-[#526879] mt-1">
              {locale === 'fr'
                ? 'Notre sélection de rendez-vous incontournables au Maroc.'
                : 'Our curated selection of must-attend events in Morocco.'}
            </p>
          </div>
          <Link
            to="/events"
            className="inline-flex items-center gap-1.5 text-sm font-bold text-ocean hover:underline"
          >
            {t.hero.ctaExplore}
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>

        <div className="flex flex-wrap gap-2 mb-6">
          {CATS.map((c) => (
            <Link
              key={c}
              to={`/events?category=${c}`}
              className="px-4 py-2 rounded-full bg-white border border-bluebadge text-xs font-semibold text-ocean hover:bg-bluebadge transition"
            >
              {(t.categories as Record<string, string>)[c]}
            </Link>
          ))}
        </div>

        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-80 rounded-2xl skeleton" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
            {featured.map((ev) => (
              <EventCard key={ev.id} event={ev} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
