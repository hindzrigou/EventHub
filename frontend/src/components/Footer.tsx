import React from 'react';
import { ArrowUpRight, MapPin, Ticket } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useI18n } from '../lib/i18n';

export const Footer: React.FC = () => {
  const { locale, t } = useI18n();
  const copy =
    locale === 'fr'
      ? {
          intro: 'Concerts, culture, sport et belles découvertes : trouvez votre prochaine sortie partout au Maroc.',
          explore: 'Explorer les événements',
          discoverTitle: 'À découvrir',
          spacesTitle: 'Votre espace',
          allEvents: 'Tous les événements',
          tickets: 'Mes billets',
          organizer: 'Espace organisateur',
          locations: 'Rabat · Casablanca · Marrakech · Tanger · Fès',
          currency: 'Maroc · Prix affichés en MAD',
        }
      : {
          intro: 'Concerts, culture, sports and new experiences: find your next outing across Morocco.',
          explore: 'Explore events',
          discoverTitle: 'Discover',
          spacesTitle: 'Your space',
          allEvents: 'All events',
          tickets: 'My tickets',
          organizer: 'Organizer space',
          locations: 'Rabat · Casablanca · Marrakech · Tangier · Fez',
          currency: 'Morocco · Prices in MAD',
        };

  const categoryLinks = [
    { label: t.categories.concert, href: '/events?category=concert' },
    { label: t.categories.tech, href: '/events?category=tech' },
    { label: t.categories.culture, href: '/events?category=culture' },
    { label: t.categories.atelier, href: '/events?category=atelier' },
    { label: t.categories.sport, href: '/events?category=sport' },
  ];

  return (
    <footer className="mt-20 bg-[#071B2C] text-white">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-14 pb-6">
        <div className="grid gap-10 border-b border-white/10 pb-10 md:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr]">
          <div>
            <Link to="/" className="inline-flex items-center gap-3">
              <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-bluebadge text-ocean">
                <Ticket className="h-5 w-5" />
              </span>
              <span>
                <span className="block text-lg font-extrabold tracking-tight">EventHub</span>
                <span className="block text-xs text-white/60">{t.tagline}</span>
              </span>
            </Link>
            <p className="mt-5 max-w-md text-sm leading-6 text-white/70">{copy.intro}</p>
            <Link
              to="/events"
              className="mt-5 inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-sm font-bold text-ocean transition hover:bg-bluebadge"
            >
              {copy.explore}
              <ArrowUpRight className="h-4 w-4" />
            </Link>
          </div>

          <div>
            <h2 className="text-sm font-bold text-white">{copy.discoverTitle}</h2>
            <div className="mt-4 flex flex-col items-start gap-3">
              <Link to="/events" className="text-sm text-white/65 transition hover:text-white">
                {copy.allEvents}
              </Link>
              {categoryLinks.map((category) => (
                <Link
                  key={category.href}
                  to={category.href}
                  className="text-sm text-white/65 transition hover:text-white"
                >
                  {category.label}
                </Link>
              ))}
            </div>
          </div>

          <div>
            <h2 className="text-sm font-bold text-white">{copy.spacesTitle}</h2>
            <div className="mt-4 flex flex-col items-start gap-3">
              <Link to="/orders" className="text-sm text-white/65 transition hover:text-white">
                {copy.tickets}
              </Link>
              <Link to="/organizer" className="text-sm text-white/65 transition hover:text-white">
                {copy.organizer}
              </Link>
            </div>
            <div className="mt-6 flex items-start gap-2 text-xs leading-5 text-white/55">
              <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-bluebadge" />
              <span>{copy.locations}</span>
            </div>
          </div>
        </div>

        <div className="flex flex-col gap-3 pt-5 text-xs text-white/50 sm:flex-row sm:items-center sm:justify-between">
          <span>© {new Date().getFullYear()} EventHub Morocco</span>
          <span>{copy.currency}</span>
        </div>
      </div>
    </footer>
  );
};
