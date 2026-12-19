import React from 'react';
import { Link } from 'react-router-dom';
import { Calendar, MapPin, ArrowRight } from 'lucide-react';
import { EventItem } from '../types';
import { useI18n } from '../lib/i18n';

export const EventCard: React.FC<{ event: EventItem }> = ({ event }) => {
  const { locale, t, formatMAD, formatDate } = useI18n();
  const title = locale === 'fr' ? event.title_fr : event.title_en;
  const catLabel = (t.categories as Record<string, string>)[event.category] || event.category;
  const fallbackImg =
    'https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?auto=format&fit=crop&w=1000&q=80';

  return (
    <Link
      to={`/events/${event.id}`}
      className="group bg-white rounded-2xl border border-bluebadge overflow-hidden shadow-card hover:shadow-soft hover:-translate-y-0.5 transition-all duration-200 flex flex-col"
    >
      <div className="relative h-48 overflow-hidden bg-bluebadge/50">
        <img
          src={event.image_url || fallbackImg}
          alt={title}
          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500"
          loading="lazy"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent" />
        <div className="absolute top-3 left-3 flex items-center gap-2">
          <span className="px-2.5 py-1 rounded-full text-[11px] font-bold uppercase tracking-wide bg-white/95 text-ocean shadow-sm">
            {catLabel}
          </span>
          {event.is_sold_out && (
            <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-[#172A3A] text-white">
              {t.catalog.soldOut}
            </span>
          )}
          {!event.is_sold_out && event.is_limited_stock && (
            <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-ocean text-white">
              {t.catalog.limitedStock}
            </span>
          )}
        </div>
        <div className="absolute bottom-3 right-3 px-3 py-1 rounded-xl bg-white/95 backdrop-blur text-sm font-extrabold text-ocean shadow-sm">
          {formatMAD(event.price_mad)}
        </div>
      </div>

      <div className="p-5 flex-1 flex flex-col">
        <h3 className="text-base font-bold text-[#172A3A] group-hover:text-ocean transition line-clamp-2 mb-3">
          {title}
        </h3>

        <div className="space-y-1.5 text-xs text-[#526879] mb-4">
          <div className="flex items-center gap-2">
            <Calendar className="w-3.5 h-3.5 text-ocean shrink-0" />
            <span>{formatDate(event.starts_at)}</span>
          </div>
          <div className="flex items-center gap-2">
            <MapPin className="w-3.5 h-3.5 text-ocean shrink-0" />
            <span className="truncate">
              {event.venue}, {event.city}
            </span>
          </div>
        </div>

        <div className="mt-auto pt-3 border-t border-bluebg flex items-center justify-between text-xs">
          <span className="font-medium text-[#526879]">
            {event.available_seats} / {event.total_capacity} {t.catalog.seatsLeft}
          </span>
          <span className="inline-flex items-center gap-1 font-bold text-ocean group-hover:translate-x-0.5 transition">
            {t.catalog.viewDetails}
            <ArrowRight className="w-3.5 h-3.5" />
          </span>
        </div>
      </div>
    </Link>
  );
};
