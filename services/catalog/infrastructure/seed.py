"""Automatic idempotent seed for realistic Moroccan events in MAD across all 3 refund tiers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from catalog.infrastructure.db import CatalogOutboxRow, EventRow
from shared.outbox import build_event_envelope


async def seed_catalog_events(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        count = int((await session.execute(select(func.count(EventRow.id)))).scalar() or 0)
        if count > 0:
            return

        now = datetime.now(timezone.utc)
        samples = [
            {
                "id": "evt-mawazine-rabat-2026",
                "title_fr": "Soirée Symphonique — Voix du Maroc",
                "title_en": "Symphonic Evening — Voices of Morocco",
                "description_fr": "Un concert d'exception réunissant l'Orchestre Philharmonique et des voix contemporaines marocaines dans le cadre prestigieux du Théâtre Mohammed V.",
                "description_en": "An exceptional concert bringing together the Philharmonic Orchestra and contemporary Moroccan voices at the prestigious Mohammed V Theatre.",
                "category": "concert",
                "city": "Rabat",
                "venue": "Théâtre Mohammed V",
                "starts_at": now + timedelta(days=14, hours=3),
                "ends_at": now + timedelta(days=14, hours=6),
                "price_mad": Decimal("350.00"),
                "total_capacity": 180,
                "available_seats": 180,
                "featured": True,
                "image_url": "https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-casa-tech-summit",
                "title_fr": "Casablanca Cloud & AI Summit",
                "title_en": "Casablanca Cloud & AI Summit",
                "description_fr": "La conférence de référence sur les architectures cloud-native, l'intelligence artificielle générative et la cybersécurité en Afrique du Nord.",
                "description_en": "The flagship conference covering cloud-native architectures, generative AI, and cybersecurity in North Africa.",
                "category": "tech",
                "city": "Casablanca",
                "venue": "Anfa Park Convention Center",
                "starts_at": now + timedelta(days=7, hours=2),
                "ends_at": now + timedelta(days=7, hours=10),
                "price_mad": Decimal("490.00"),
                "total_capacity": 250,
                "available_seats": 250,
                "featured": True,
                "image_url": "https://images.unsplash.com/photo-1540575467063-178a50c2df87?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-marrakech-jazz-nights",
                "title_fr": "Nuits Jazz & Gnawa à la Menara",
                "title_en": "Jazz & Gnawa Nights at Menara",
                "description_fr": "Fusion envoûtante entre rythmes Gnawa et jazz moderne sous les étoiles de Marrakech. Places très limitées.",
                "description_en": "An enchanting fusion of Gnawa rhythms and modern jazz under the Marrakech stars. Very limited seats.",
                "category": "concert",
                "city": "Marrakech",
                "venue": "Jardins de la Menara",
                "starts_at": now + timedelta(hours=36),  # 24-48h -> 50% refund tier
                "ends_at": now + timedelta(hours=40),
                "price_mad": Decimal("280.00"),
                "total_capacity": 60,
                "available_seats": 8,  # Limited stock badge!
                "featured": True,
                "image_url": "https://images.unsplash.com/photo-1501386761578-eac5c94b800a?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-tanger-ux-workshop",
                "title_fr": "Atelier Design System & UX Moderne",
                "title_en": "Modern UX & Design Systems Workshop",
                "description_fr": "Atelier pratique intensif animé par des designers seniors pour concevoir des interfaces accessibles et durables.",
                "description_en": "Hands-on intensive workshop led by senior designers on building accessible and scalable interfaces.",
                "category": "atelier",
                "city": "Tanger",
                "venue": "Technopark Tanger",
                "starts_at": now + timedelta(hours=18),  # <24h -> 0% refund tier
                "ends_at": now + timedelta(hours=22),
                "price_mad": Decimal("190.00"),
                "total_capacity": 40,
                "available_seats": 40,
                "featured": False,
                "image_url": "https://images.unsplash.com/photo-1531403009284-440f080d1e12?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-fes-patrimoine-conf",
                "title_fr": "Forum Architecture & Patrimoine de Fès",
                "title_en": "Fez Architecture & Heritage Forum",
                "description_fr": "Rencontres entre architectes, historiens et artisans autour de la préservation innovante des médinas marocaines.",
                "description_en": "Discussions between architects, historians, and artisans on innovative preservation of Moroccan medinas.",
                "category": "conference",
                "city": "Fès",
                "venue": "Palais des Congrès de Fès",
                "starts_at": now + timedelta(days=21),
                "ends_at": now + timedelta(days=21, hours=7),
                "price_mad": Decimal("150.00"),
                "total_capacity": 120,
                "available_seats": 120,
                "featured": False,
                "image_url": "https://images.unsplash.com/photo-1539020140153-e479b8c22e70?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-rabat-semi-marathon",
                "title_fr": "Run Rabat by Night — 10 km",
                "title_en": "Run Rabat by Night — 10 km",
                "description_fr": "Course nocturne conviviale longeant la Corniche et la Tour Hassan. Dossard, puce chrono et médaille inclus.",
                "description_en": "Scenic night race along the Corniche and Hassan Tower. Bib, timing chip, and medal included.",
                "category": "sport",
                "city": "Rabat",
                "venue": "Esplanade de la Tour Hassan",
                "starts_at": now + timedelta(days=10, hours=5),
                "ends_at": now + timedelta(days=10, hours=8),
                "price_mad": Decimal("120.00"),
                "total_capacity": 400,
                "available_seats": 400,
                "featured": True,
                "image_url": "https://images.unsplash.com/photo-1552674605-db6ffd4facb5?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-casa-startup-pitch",
                "title_fr": "Demo Day — Startups & Investisseurs",
                "title_en": "Demo Day — Startups & Investors",
                "description_fr": "15 startups marocaines prometteuses pitchent devant un jury d'investisseurs régionaux et internationaux.",
                "description_en": "15 promising Moroccan startups pitch live to a panel of regional and international investors.",
                "category": "conference",
                "city": "Casablanca",
                "venue": "Casablanca Finance City Tower",
                "starts_at": now + timedelta(hours=32),  # 24-48h -> 50% refund tier
                "ends_at": now + timedelta(hours=36),
                "price_mad": Decimal("250.00"),
                "total_capacity": 100,
                "available_seats": 100,
                "featured": False,
                "image_url": "https://images.unsplash.com/photo-1515187029135-18ee286d815b?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-marrakech-ceramique",
                "title_fr": "Atelier Céramique & Zellige Contemporain",
                "title_en": "Contemporary Ceramic & Zellige Workshop",
                "description_fr": "Initiez-vous aux techniques traditionnelles de l'argile et du motif géométrique avec un maître artisan.",
                "description_en": "Learn traditional clay and geometric pattern craft alongside a master Moroccan artisan.",
                "category": "atelier",
                "city": "Marrakech",
                "venue": "Riad Arts & Matières",
                "starts_at": now + timedelta(days=5),
                "ends_at": now + timedelta(days=5, hours=4),
                "price_mad": Decimal("320.00"),
                "total_capacity": 24,
                "available_seats": 24,
                "featured": False,
                "image_url": "https://images.unsplash.com/photo-1565193566173-7a0ee3dbe261?auto=format&fit=crop&w=1200&q=80",
            },
            {
                "id": "evt-tanger-dev-bootcamp",
                "title_fr": "Journée Microservices & Kubernetes",
                "title_en": "Microservices & Kubernetes Bootcamp",
                "description_fr": "Formation intensive sur l'Event Sourcing, CQRS, RabbitMQ et l'observabilité OpenTelemetry.",
                "description_en": "Intensive hands-on day covering Event Sourcing, CQRS, RabbitMQ, and OpenTelemetry observability.",
                "category": "tech",
                "city": "Tanger",
                "venue": "Université Internationale — Campus Nord",
                "starts_at": now + timedelta(days=9),
                "ends_at": now + timedelta(days=9, hours=8),
                "price_mad": Decimal("420.00"),
                "total_capacity": 50,
                "available_seats": 50,
                "featured": False,
                "image_url": "https://images.unsplash.com/photo-1517245386807-bb43f82c33c4?auto=format&fit=crop&w=1200&q=80",
            },
        ]

        for s in samples:
            row = EventRow(
                id=s["id"],
                title_fr=s["title_fr"],
                title_en=s["title_en"],
                description_fr=s["description_fr"],
                description_en=s["description_en"],
                category=s["category"],
                city=s["city"],
                venue=s["venue"],
                starts_at=s["starts_at"],
                ends_at=s["ends_at"],
                price_mad=s["price_mad"],
                total_capacity=s["total_capacity"],
                available_seats=s["available_seats"],
                status="PUBLISHED",
                organizer_id="organizer-seed",
                organizer_name="Karim El Fassi",
                image_url=s["image_url"],
                featured=s["featured"],
                version=1,
            )
            session.add(row)
            env = build_event_envelope(
                event_type="EventCreated",
                aggregate_type="Event",
                aggregate_id=row.id,
                data={
                    "event_id": row.id,
                    "title_fr": row.title_fr,
                    "title_en": row.title_en,
                    "city": row.city,
                    "category": row.category,
                    "price_mad": float(row.price_mad),
                    "total_capacity": row.total_capacity,
                    "available_seats": row.available_seats,
                    "organizer_id": row.organizer_id,
                    "organizer_name": row.organizer_name,
                    "status": row.status,
                },
            )
            session.add(
                CatalogOutboxRow(
                    routing_key="event.created",
                    event_type="EventCreated",
                    payload=env,
                )
            )
        await session.commit()
