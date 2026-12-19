export type Locale = 'fr' | 'en';

export interface EventItem {
  id: string;
  title_fr: string;
  title_en: string;
  description_fr: string;
  description_en: string;
  category: string;
  city: string;
  venue: string;
  starts_at: string;
  ends_at?: string | null;
  price_mad: number;
  total_capacity: number;
  available_seats: number;
  sold_seats: number;
  status: 'DRAFT' | 'PUBLISHED' | 'ARCHIVED';
  organizer_id: string;
  organizer_name: string;
  image_url?: string | null;
  featured: boolean;
  is_sold_out: boolean;
  is_limited_stock: boolean;
  version: number;
}

export interface EventListResponse {
  items: EventItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface OrderItem {
  order_id: string;
  user_id: string;
  user_email: string;
  user_name: string;
  event_id: string;
  event_title_fr: string;
  event_title_en: string;
  event_city: string;
  event_venue: string;
  event_starts_at: string;
  quantity: number;
  unit_price_mad: number;
  total_mad: number;
  currency: string;
  locale: Locale;
  status: 'PENDING_PAYMENT' | 'CONFIRMED' | 'PAYMENT_FAILED' | 'EXPIRED' | 'CANCELLED';
  expires_at?: string | null;
  payment_id?: string | null;
  refund_amount_mad: number;
  refund_percentage: number;
  failure_reason?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface CancellationPreview {
  order_id: string;
  status: string;
  can_cancel: boolean;
  hours_remaining: number;
  refund_percentage: number;
  refund_tier: 'FULL' | 'PARTIAL' | 'NONE';
  refund_amount_mad: number;
  original_amount_mad: number;
}

export interface TicketItem {
  ticket_id: string;
  ticket_code: string;
  order_id: string;
  user_id: string;
  user_email: string;
  user_name: string;
  event_id: string;
  event_title_fr: string;
  event_title_en: string;
  event_city: string;
  event_venue: string;
  event_starts_at: string;
  price_mad: number;
  currency: string;
  locale: Locale;
  status: 'ISSUED' | 'CHECKED_IN' | 'CANCELLED';
  has_qr: boolean;
  has_pdf: boolean;
  checked_in_at?: string | null;
  checked_in_by?: string | null;
}

export interface SloMetric {
  id: string;
  label_fr: string;
  label_en: string;
  target: string;
  value: number;
  unit: string;
  healthy: boolean;
}

export interface AnalyticsDashboard {
  kpis: {
    gross_revenue_mad: number;
    refunded_mad: number;
    net_revenue_mad: number;
    seats_sold: number;
    seats_reserved_active: number;
    available_seats: number;
    total_capacity: number;
    tickets_checked_in: number;
    occupancy_rate: number;
    checkin_rate: number;
    orders_confirmed: number;
    orders_cancelled: number;
    orders_expired: number;
    orders_failed: number;
  };
  by_event: Array<{
    event_id: string;
    title_fr: string;
    title_en: string;
    city: string;
    category: string;
    total_capacity: number;
    available_seats: number;
    net_revenue_mad: number;
    seats_sold: number;
    tickets_checked_in: number;
    occupancy_rate: number;
  }>;
  by_organizer: Array<{
    organizer_name: string;
    events_count: number;
    seats_sold: number;
    net_revenue_mad: number;
  }>;
  order_statuses: Record<string, number>;
  projection_meta: {
    total_events_replayed: number;
    last_replayed_at: string | null;
  };
  slos: SloMetric[];
  red: {
    rate_rps: number;
    error_rps: number;
    booking_p95_ms: number;
    payment_p95_ms: number;
    dlq_messages: number;
  };
}

export interface ServiceHealthItem {
  service: string;
  status: 'UP' | 'DEGRADED' | 'DOWN';
  http_status?: number;
  latency_ms: number;
  error?: string;
}
