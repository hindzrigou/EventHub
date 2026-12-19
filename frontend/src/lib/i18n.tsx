import React, { createContext, useContext, useState } from 'react';
import { Locale } from '../types';

const translations = {
  fr: {
    appName: 'EventHub',
    tagline: 'Billetterie & événements d’exception au Maroc',
    nav: {
      home: 'Accueil',
      catalog: 'Événements',
      orders: 'Mes billets',
      organizer: 'Organisateur',
      admin: 'Admin',
      login: 'Connexion',
      logout: 'Déconnexion',
    },
    hero: {
      badge: 'Plateforme officielle • Paiement sécurisé en MAD',
      title: 'Vivez les plus beaux événements au Maroc.',
      subtitle:
        'Concerts, conférences tech, ateliers créatifs et courses nocturnes. Réservation instantanée avec garantie zéro survente et billets PDF signés.',
      ctaExplore: 'Explorer le catalogue',
      ctaOrganizer: 'Espace organisateur',
    },
    trust: {
      stock: 'Stock temps réel',
      stockDesc: 'Protection atomique anti-survente sur chaque place.',
      ttl: 'Blocage 10 minutes',
      ttlDesc: 'Vos places sont réservées pendant votre paiement.',
      pdf: 'Billets QR & PDF',
      pdfDesc: 'Générés automatiquement et envoyés par email.',
      refund: 'Annulation transparente',
      refundDesc: '100 % ≥ 48h · 50 % 24–48h · 0 % < 24h.',
    },
    categories: {
      all: 'Toutes',
      concert: 'Concerts',
      tech: 'Tech',
      conference: 'Conférences',
      atelier: 'Ateliers',
      sport: 'Sport',
      culture: 'Culture',
    },
    catalog: {
      title: 'Catalogue d’événements',
      subtitle: 'Trouvez votre prochaine expérience parmi nos événements au Maroc.',
      searchPlaceholder: 'Rechercher un événement, une ville, un lieu...',
      cityAll: 'Toutes les villes',
      availableOnly: 'Places disponibles',
      maxPrice: 'Prix max (MAD)',
      sort: 'Trier par',
      sortDate: 'Date (plus proche)',
      sortPriceAsc: 'Prix croissant',
      sortPriceDesc: 'Prix décroissant',
      sortPopular: 'Popularité',
      limitedStock: 'Places limitées',
      soldOut: 'Complet',
      seatsLeft: 'places restantes',
      empty: 'Aucun événement ne correspond à vos filtres.',
      resetFilters: 'Réinitialiser les filtres',
      viewDetails: 'Voir l’événement',
    },
    detail: {
      back: 'Retour au catalogue',
      about: 'À propos de l’événement',
      venue: 'Lieu',
      date: 'Date & heure',
      availability: 'Disponibilité en direct',
      quantity: 'Nombre de places',
      total: 'Total à payer',
      reserveBtn: 'Réserver maintenant',
      loginToBook: 'Connectez-vous pour réserver',
      policyTitle: 'Politique d’annulation & remboursement',
      policy48: '≥ 48h avant l’événement : remboursement intégral (100 %)',
      policy24: 'Entre 24h et 48h : remboursement partiel (50 %)',
      policyLess: 'Moins de 24h : non remboursable (0 %)',
      organizer: 'Organisé par',
      holdNote: 'Les places sélectionnées seront bloquées pendant 10 minutes.',
    },
    checkout: {
      title: 'Finaliser votre réservation',
      ttlLabel: 'Temps restant pour payer',
      ttlWarning: 'Dépêchez-vous, votre réservation expire bientôt !',
      ttlExpired: 'Votre délai de 10 minutes est écoulé. Les places ont été libérées.',
      backToCatalog: 'Retourner au catalogue',
      summary: 'Récapitulatif de commande',
      unitPrice: 'Prix unitaire',
      qty: 'Quantité',
      total: 'Total',
      demoMode: 'Mode de simulation paiement (Démo Saga)',
      modeSuccess: 'Succès immédiat (nominal)',
      modeDeclined: 'Refus bancaire (compensation)',
      modeTimeout: 'Timeout prestataire (résilience)',
      modeOutage: 'Panne externe (Circuit Breaker)',
      payNow: 'Payer en toute sécurité',
      processing: 'Traitement du paiement...',
      idempotencyHint: 'Requête protégée par Idempotency-Key contre le double débit.',
      successTitle: 'Paiement confirmé !',
      successDesc: 'Vos billets électroniques sont en cours de génération.',
      viewTickets: 'Voir mes billets',
    },
    orders: {
      title: 'Mes commandes & billets',
      subtitle: 'Suivez vos réservations, téléchargez vos billets PDF et gérez vos annulations.',
      tabOrders: 'Commandes',
      tabTickets: 'Billets électroniques',
      emptyOrders: 'Vous n’avez pas encore de commande.',
      emptyTickets: 'Aucun billet émis pour le moment.',
      payResume: 'Finaliser le paiement',
      cancelBtn: 'Annuler',
      downloadPdf: 'Télécharger PDF',
      showQr: 'Afficher QR',
      pdfPending: 'PDF en génération…',
      cancelModalTitle: 'Confirmer l’annulation',
      cancelModalDesc: 'Voici le montant exact qui vous sera remboursé selon le barème 48h / 24h :',
      hoursLeft: 'Délai restant avant l’événement',
      refundRate: 'Taux de remboursement',
      refundAmount: 'Montant remboursé',
      confirmCancel: 'Confirmer l’annulation',
      close: 'Fermer',
    },
    organizer: {
      title: 'Espace Organisateur',
      subtitle: 'Gérez vos événements, suivez vos revenus CQRS et validez les billets à l’entrée.',
      tabEvents: 'Mes événements',
      tabAnalytics: 'Analytics CQRS',
      tabScanner: 'Scanner QR',
      newEvent: 'Nouvel événement',
      editEvent: 'Modifier',
      deleteEvent: 'Supprimer',
      saveEvent: 'Enregistrer',
      netRevenue: 'Revenus nets (MAD)',
      seatsSold: 'Places vendues',
      activeHolds: 'Réservations actives (TTL)',
      checkins: 'Billets validés',
      occupancy: 'Taux de remplissage',
      revenueByEvent: 'Revenus nets par événement (MAD)',
      statusDistribution: 'Répartition des commandes',
      scannerTitle: 'Contrôle d’accès & Check-in QR',
      scannerManualPlaceholder: 'Coller ou saisir le code billet (ex. EVH-...)',
      scannerSubmit: 'Valider le billet',
      startCam: 'Activer la caméra',
      stopCam: 'Arrêter la caméra',
      valid: 'Billet valide — Entrée autorisée',
      alreadyUsed: 'Billet déjà utilisé',
      cancelled: 'Billet annulé',
      invalid: 'Billet invalide ou introuvable',
    },
    admin: {
      title: 'Supervision Administrateur',
      subtitle: 'Santé des microservices, métriques RED, SLOs et replay CQRS.',
      servicesHealth: 'État des services backend',
      slosTitle: 'SLOs en direct',
      replayBtn: 'Rejouer les projections CQRS',
      replayConfirm: 'Relancer le calcul déterministe complet depuis le journal d’événements ?',
      consolesTitle: 'Consoles locales d’exploitation',
      eventsReplayed: 'Événements rejoués',
      lastReplay: 'Dernier replay',
    },
    status: {
      PENDING_PAYMENT: 'En attente de paiement',
      CONFIRMED: 'Confirmée',
      PAYMENT_FAILED: 'Paiement échoué',
      EXPIRED: 'Expirée',
      CANCELLED: 'Annulée',
      ISSUED: 'Valide',
      CHECKED_IN: 'Scanné',
      DRAFT: 'Brouillon',
      PUBLISHED: 'Publié',
      ARCHIVED: 'Archivé',
    },
  },
  en: {
    appName: 'EventHub',
    tagline: 'Premier ticketing & events platform in Morocco',
    nav: {
      home: 'Home',
      catalog: 'Events',
      orders: 'My Tickets',
      organizer: 'Organizer',
      admin: 'Admin',
      login: 'Sign in',
      logout: 'Sign out',
    },
    hero: {
      badge: 'Official platform • Secure MAD checkout',
      title: 'Experience Morocco’s finest events.',
      subtitle:
        'Concerts, tech summits, craft workshops, and night runs. Instant booking with zero-overselling protection and signed PDF e-tickets.',
      ctaExplore: 'Explore events',
      ctaOrganizer: 'Organizer studio',
    },
    trust: {
      stock: 'Real-time stock',
      stockDesc: 'Atomic anti-overselling locking on every seat.',
      ttl: '10-minute hold',
      ttlDesc: 'Your seats stay reserved while you check out.',
      pdf: 'QR & PDF tickets',
      pdfDesc: 'Generated automatically and sent by email.',
      refund: 'Clear refund policy',
      refundDesc: '100% ≥ 48h · 50% 24–48h · 0% < 24h.',
    },
    categories: {
      all: 'All',
      concert: 'Concerts',
      tech: 'Tech',
      conference: 'Conferences',
      atelier: 'Workshops',
      sport: 'Sports',
      culture: 'Culture',
    },
    catalog: {
      title: 'Event Catalog',
      subtitle: 'Discover your next unforgettable experience across Morocco.',
      searchPlaceholder: 'Search by event, city, or venue...',
      cityAll: 'All cities',
      availableOnly: 'Available seats only',
      maxPrice: 'Max price (MAD)',
      sort: 'Sort by',
      sortDate: 'Date (soonest)',
      sortPriceAsc: 'Price: low to high',
      sortPriceDesc: 'Price: high to low',
      sortPopular: 'Most popular',
      limitedStock: 'Limited seats',
      soldOut: 'Sold out',
      seatsLeft: 'seats left',
      empty: 'No events match your current filters.',
      resetFilters: 'Reset filters',
      viewDetails: 'View event',
    },
    detail: {
      back: 'Back to catalog',
      about: 'About this event',
      venue: 'Venue',
      date: 'Date & time',
      availability: 'Live availability',
      quantity: 'Number of tickets',
      total: 'Total amount',
      reserveBtn: 'Reserve seats',
      loginToBook: 'Sign in to reserve',
      policyTitle: 'Cancellation & refund policy',
      policy48: '≥ 48h before event: full refund (100%)',
      policy24: '24h to 48h before: partial refund (50%)',
      policyLess: 'Under 24h before: non-refundable (0%)',
      organizer: 'Organized by',
      holdNote: 'Selected seats are held exclusively for 10 minutes.',
    },
    checkout: {
      title: 'Complete your booking',
      ttlLabel: 'Time left to pay',
      ttlWarning: 'Hurry up, your reservation expires soon!',
      ttlExpired: 'Your 10-minute hold has expired. The seats have been released.',
      backToCatalog: 'Back to catalog',
      summary: 'Order summary',
      unitPrice: 'Unit price',
      qty: 'Quantity',
      total: 'Total',
      demoMode: 'Simulated payment mode (Saga Demo)',
      modeSuccess: 'Immediate success (nominal)',
      modeDeclined: 'Card declined (compensation)',
      modeTimeout: 'Provider timeout (resilience)',
      modeOutage: 'External outage (Circuit Breaker)',
      payNow: 'Pay securely',
      processing: 'Processing payment...',
      idempotencyHint: 'Protected with Idempotency-Key against double charges.',
      successTitle: 'Payment confirmed!',
      successDesc: 'Your e-tickets are being generated right now.',
      viewTickets: 'View my tickets',
    },
    orders: {
      title: 'My Orders & Tickets',
      subtitle: 'Track reservations, download PDF tickets, and manage cancellations.',
      tabOrders: 'Orders',
      tabTickets: 'E-Tickets',
      emptyOrders: 'You have not placed any orders yet.',
      emptyTickets: 'No e-tickets issued yet.',
      payResume: 'Complete payment',
      cancelBtn: 'Cancel',
      downloadPdf: 'Download PDF',
      showQr: 'Show QR',
      pdfPending: 'Generating PDF…',
      cancelModalTitle: 'Confirm cancellation',
      cancelModalDesc: 'Exact refund calculation based on the 48h / 24h policy:',
      hoursLeft: 'Time remaining before event',
      refundRate: 'Refund rate',
      refundAmount: 'Refunded amount',
      confirmCancel: 'Confirm cancellation',
      close: 'Close',
    },
    organizer: {
      title: 'Organizer Studio',
      subtitle: 'Manage events, monitor CQRS revenue, and scan tickets at entry.',
      tabEvents: 'My Events',
      tabAnalytics: 'CQRS Analytics',
      tabScanner: 'QR Scanner',
      newEvent: 'New event',
      editEvent: 'Edit',
      deleteEvent: 'Delete',
      saveEvent: 'Save',
      netRevenue: 'Net revenue (MAD)',
      seatsSold: 'Tickets sold',
      activeHolds: 'Active holds (TTL)',
      checkins: 'Checked-in tickets',
      occupancy: 'Occupancy rate',
      revenueByEvent: 'Net revenue by event (MAD)',
      statusDistribution: 'Order status breakdown',
      scannerTitle: 'Access Control & QR Check-in',
      scannerManualPlaceholder: 'Paste or type ticket code (e.g. EVH-...)',
      scannerSubmit: 'Validate ticket',
      startCam: 'Start camera',
      stopCam: 'Stop camera',
      valid: 'Valid ticket — Entry granted',
      alreadyUsed: 'Ticket already used',
      cancelled: 'Ticket cancelled',
      invalid: 'Invalid or unknown ticket',
    },
    admin: {
      title: 'Admin Console',
      subtitle: 'Microservice health, RED metrics, SLOs, and CQRS replay.',
      servicesHealth: 'Backend service health',
      slosTitle: 'Live SLOs',
      replayBtn: 'Replay CQRS projections',
      replayConfirm: 'Rebuild all read projections deterministically from the event log?',
      consolesTitle: 'Local operational consoles',
      eventsReplayed: 'Events replayed',
      lastReplay: 'Last replay',
    },
    status: {
      PENDING_PAYMENT: 'Pending payment',
      CONFIRMED: 'Confirmed',
      PAYMENT_FAILED: 'Payment failed',
      EXPIRED: 'Expired',
      CANCELLED: 'Cancelled',
      ISSUED: 'Valid',
      CHECKED_IN: 'Checked in',
      DRAFT: 'Draft',
      PUBLISHED: 'Published',
      ARCHIVED: 'Archived',
    },
  },
};

type Dict = typeof translations.fr;

interface I18nCtx {
  locale: Locale;
  setLocale: (l: Locale) => void;
  t: Dict;
  formatMAD: (amount: number) => string;
  formatDate: (iso: string) => string;
}

const I18nContext = createContext<I18nCtx | null>(null);

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [locale, setLocaleState] = useState<Locale>(() => {
    const saved = localStorage.getItem('eventhub_locale');
    return saved === 'en' ? 'en' : 'fr';
  });

  const setLocale = (l: Locale) => {
    setLocaleState(l);
    localStorage.setItem('eventhub_locale', l);
  };

  const formatMAD = (amount: number) => {
    const num = Number.isFinite(amount) ? amount : 0;
    const formatted = new Intl.NumberFormat(locale === 'fr' ? 'fr-MA' : 'en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num);
    return `${formatted} MAD`;
  };

  const formatDate = (iso: string) => {
    if (!iso) return '—';
    const d = new Date(iso);
    return new Intl.DateTimeFormat(locale === 'fr' ? 'fr-FR' : 'en-GB', {
      weekday: 'short',
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(d);
  };

  return (
    <I18nContext.Provider
      value={{ locale, setLocale, t: translations[locale], formatMAD, formatDate }}
    >
      {children}
    </I18nContext.Provider>
  );
};

export const useI18n = () => {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error('useI18n must be used within I18nProvider');
  return ctx;
};
