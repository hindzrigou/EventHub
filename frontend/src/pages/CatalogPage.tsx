import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Search, SlidersHorizontal, CalendarX2 } from 'lucide-react';
import { EventItem, EventListResponse } from '../types';
import { apiRequest } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { EventCard } from '../components/EventCard';

const CITIES = ['Rabat', 'Casablanca', 'Marrakech', 'Tanger', 'Fès'];
const CATEGORIES = ['concert', 'tech', 'conference', 'atelier', 'sport', 'culture'];

export const CatalogPage: React.FC = () => {
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();

  const [q, setQ] = useState(params.get('q') || '');
  const [category, setCategory] = useState(params.get('category') || '');
  const [city, setCity] = useState(params.get('city') || '');
  const [availableOnly, setAvailableOnly] = useState(false);
  const [maxPrice, setMaxPrice] = useState('');
  const [sort, setSort] = useState('date_asc');

  const [items, setItems] = useState<EventItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const query = new URLSearchParams();
    if (q.trim()) query.set('q', q.trim());
    if (category) query.set('category', category);
    if (city) query.set('city', city);
    if (availableOnly) query.set('available_only', 'true');
    if (maxPrice) query.set('max_price', maxPrice);
    query.set('sort', sort);
    query.set('page_size', '24');

    setLoading(true);
    const timer = setTimeout(() => {
      apiRequest<EventListResponse>(`/api/v1/events?${query.toString()}`)
        .then((res) => {
          setItems(res.items);
          setTotal(res.total);
        })
        .catch(() => setItems([]))
        .finally(() => setLoading(false));
    }, 180);
    return () => clearTimeout(timer);
  }, [q, category, city, availableOnly, maxPrice, sort]);

  const reset = () => {
    setQ('');
    setCategory('');
    setCity('');
    setAvailableOnly(false);
    setMaxPrice('');
    setSort('date_asc');
    setParams({});
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      <div className="mb-8">
        <h1 className="text-3xl font-extrabold text-[#172A3A]">{t.catalog.title}</h1>
        <p className="text-sm text-[#526879] mt-1">{t.catalog.subtitle}</p>
      </div>

      {/* Filters Card */}
      <div className="bg-white rounded-2xl border border-bluebadge p-5 shadow-card mb-8 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="md:col-span-5 relative">
            <Search className="w-4 h-4 text-[#526879] absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t.catalog.searchPlaceholder}
              className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-bluebadge bg-bluebg/50 text-sm focus:outline-none focus:ring-2 focus:ring-ocean/30 focus:border-ocean"
            />
          </div>

          <div className="md:col-span-3">
            <select
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl border border-bluebadge bg-white text-sm focus:outline-none focus:ring-2 focus:ring-ocean/30"
            >
              <option value="">{t.catalog.cityAll}</option>
              {CITIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div className="md:col-span-2">
            <input
              type="number"
              min="0"
              value={maxPrice}
              onChange={(e) => setMaxPrice(e.target.value)}
              placeholder={t.catalog.maxPrice}
              className="w-full px-3.5 py-2.5 rounded-xl border border-bluebadge bg-white text-sm focus:outline-none focus:ring-2 focus:ring-ocean/30"
            />
          </div>

          <div className="md:col-span-2">
            <select
              value={sort}
              onChange={(e) => setSort(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl border border-bluebadge bg-white text-sm focus:outline-none focus:ring-2 focus:ring-ocean/30"
            >
              <option value="date_asc">{t.catalog.sortDate}</option>
              <option value="price_asc">{t.catalog.sortPriceAsc}</option>
              <option value="price_desc">{t.catalog.sortPriceDesc}</option>
              <option value="popular">{t.catalog.sortPopular}</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-bluebg">
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setCategory('')}
              className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition ${
                category === ''
                  ? 'bg-ocean text-white'
                  : 'bg-bluebg text-ocean hover:bg-bluebadge'
              }`}
            >
              {t.categories.all}
            </button>
            {CATEGORIES.map((cat) => (
              <button
                key={cat}
                onClick={() => setCategory(cat)}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition ${
                  category === cat
                    ? 'bg-ocean text-white'
                    : 'bg-bluebg text-ocean hover:bg-bluebadge'
                }`}
              >
                {(t.categories as Record<string, string>)[cat]}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-4">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-[#3E5363] cursor-pointer">
              <input
                type="checkbox"
                checked={availableOnly}
                onChange={(e) => setAvailableOnly(e.target.checked)}
                className="rounded border-bluebadge text-ocean focus:ring-ocean"
              />
              {t.catalog.availableOnly}
            </label>
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-ocean">
              <SlidersHorizontal className="w-3.5 h-3.5" />
              {total}
            </span>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-80 rounded-2xl skeleton" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="bg-white rounded-2xl border border-bluebadge p-14 text-center shadow-card">
          <CalendarX2 className="w-12 h-12 text-blueaccent mx-auto mb-3" />
          <p className="text-base font-semibold text-[#172A3A] mb-4">{t.catalog.empty}</p>
          <button
            onClick={reset}
            className="px-5 py-2.5 rounded-xl bg-ocean text-white text-sm font-semibold hover:bg-ocean-hover transition"
          >
            {t.catalog.resetFilters}
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
          {items.map((ev) => (
            <EventCard key={ev.id} event={ev} />
          ))}
        </div>
      )}
    </div>
  );
};
