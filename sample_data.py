"""Insert realistic sample movies, theatres, shows, and seats into DynamoDB."""

from __future__ import annotations

import logging
from datetime import date, timedelta

from config import Config
from dynamodb_setup import ensure_tables_exist
from services.dynamodb_service import DynamoDBService

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


LEGACY_SAMPLE_MOVIE_IDS = [
    "MOV-NEON-HORIZON",
    "MOV-CRIMSON-PROTOCOL",
    "MOV-SHADOW-SYMPHONY",
    "MOV-VELVET-MONSOON",
    "MOV-STARLIGHT-EXPRESS",
    "MOV-MIDNIGHT-CAFE",
]

SAMPLE_MOVIES = [
    {
        "movie_id": "MOV-PUSHPA-2",
        "movie_name": "Pushpa 2: The Rule",
        "genre": "Action",
        "language": "Telugu",
        "duration": "3h 20m",
        "rating": "8.7",
        "description": (
            "Pushpa Raj expands his red sandalwood syndicate across international borders while "
            "facing relentless rivalry from SP Bhanwar Singh Shekhawat."
        ),
        "release_date": "2024-12-05",
        "poster_url": "/static/images/posters/push.jpeg",
        "ticket_price": 250,
        "is_active": True,
    },
    {
        "movie_id": "MOV-KALKI-2898-AD",
        "movie_name": "Kalki 2898 AD",
        "genre": "Sci-Fi",
        "language": "Telugu",
        "duration": "3h 01m",
        "rating": "8.8",
        "description": (
            "Set in a dystopian 2898 AD, a bounty hunter from Kashi crosses paths with rebels "
            "protecting a sacred unborn child foretold to usher in a new era."
        ),
        "release_date": "2024-06-27",
        "poster_url": "/static/images/posters/kal.jpeg",
        "ticket_price": 250,
        "is_active": True,
    },
    {
        "movie_id": "MOV-DEVARA",
        "movie_name": "Devara",
        "genre": "Action",
        "language": "Telugu",
        "duration": "2h 58m",
        "rating": "8.3",
        "description": (
            "A fearless guardian of coastal villages takes a stand against smuggling along the "
            "Red Sea, leaving behind a legacy of mystery and dread."
        ),
        "release_date": "2024-09-27",
        "poster_url": "/static/images/posters/dev.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-GAME-CHANGER",
        "movie_name": "Game Changer",
        "genre": "Thriller",
        "language": "Telugu",
        "duration": "2h 45m",
        "rating": "8.2",
        "description": (
            "An uncompromising IAS officer wages a high-stakes battle against corrupt political "
            "brokers to restore clean and fair elections."
        ),
        "release_date": "2025-01-10",
        "poster_url": "/static/images/posters/game.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-HANU-MAN",
        "movie_name": "Hanu-Man",
        "genre": "Fantasy",
        "language": "Telugu",
        "duration": "2h 38m",
        "rating": "8.6",
        "description": (
            "In the quiet village of Anjanadri, an ordinary young man gains mystical powers from "
            "a sacred relic and rises to defend his people."
        ),
        "release_date": "2024-01-12",
        "poster_url": "/static/images/posters/hanu.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-SALAAR",
        "movie_name": "Salaar",
        "genre": "Action",
        "language": "Kannada",
        "duration": "2h 55m",
        "rating": "8.5",
        "description": (
            "Bound by a childhood promise, a quiet powerhouse returns to the ruthless city-state "
            "of Khansaar to stand beside his friend against warring clans."
        ),
        "release_date": "2023-12-22",
        "poster_url": "/static/images/posters/sal.jpeg",
        "ticket_price": 220,
        "is_active": True,
    },
    {
        "movie_id": "MOV-RRR",
        "movie_name": "RRR",
        "genre": "Period",
        "language": "Telugu",
        "duration": "3h 07m",
        "rating": "9.0",
        "description": (
            "In 1920s colonial India, two legendary revolutionaries forge an unstoppable bond "
            "before destiny pits their loyalties against each other."
        ),
        "release_date": "2022-03-25",
        "poster_url": "/static/images/posters/r.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-BAAHUBALI-2",
        "movie_name": "Baahubali 2",
        "genre": "Epic",
        "language": "Telugu",
        "duration": "2h 47m",
        "rating": "9.1",
        "description": (
            "Mahendra Baahubali uncovers the truth of his noble father's betrayal and marches "
            "back to Mahishmati to reclaim the throne."
        ),
        "release_date": "2017-04-28",
        "poster_url": "/static/images/posters/bahu.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-HI-NANNA",
        "movie_name": "Hi Nanna",
        "genre": "Drama",
        "language": "Telugu",
        "duration": "2h 35m",
        "rating": "8.4",
        "description": (
            "A devoted single father and his curious six-year-old daughter meet a warm stranger "
            "who unlocks forgotten chapters of love and family."
        ),
        "release_date": "2023-12-07",
        "poster_url": "/static/images/posters/hi.jpeg",
        "ticket_price": 180,
        "is_active": True,
    },
    {
        "movie_id": "MOV-ARJUN-REDDY",
        "movie_name": "Arjun Reddy",
        "genre": "Romance",
        "language": "Hindi",
        "duration": "3h 02m",
        "rating": "8.3",
        "description": (
            "A brilliant yet volatile young surgeon spirals into self-destruction after heartbreak, "
            "embarking on a raw journey toward redemption."
        ),
        "release_date": "2017-08-25",
        "poster_url": "/static/images/posters/arjun.jpeg",
        "ticket_price": 180,
        "is_active": True,
    },
    {
        "movie_id": "MOV-EETHA",
        "movie_name": "Eetha",
        "genre": "Drama",
        "language": "Hindi",
        "duration": "2h 20m",
        "rating": "8.5",
        "description": (
            "Dinesh Vijan presents Eetha, directed by Laxman Utekar with music by Ajay-Atul."
        ),
        "release_date": "2026-08-28",
        "poster_url": "/static/images/posters/eetha.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-ABOVE-THE-BELOW",
        "movie_name": "Above the Below",
        "genre": "Sci-Fi",
        "language": "English",
        "duration": "2h 05m",
        "rating": "8.2",
        "description": (
            "Starring Idris Elba in a high-stakes survival thriller: Rise to Survive."
        ),
        "release_date": "2026-06-19",
        "poster_url": "/static/images/posters/above the below.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-BAD-DAY",
        "movie_name": "Bad Day",
        "genre": "Comedy",
        "language": "English",
        "duration": "1h 55m",
        "rating": "8.0",
        "description": (
            "An ordinary morning turns into a chaotic citywide pursuit when everything goes wrong at once."
        ),
        "release_date": "2026-07-10",
        "poster_url": "/static/images/posters/bad day.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-IDUPU-KAYITHAM",
        "movie_name": "Idupu Kayitham",
        "genre": "Drama",
        "language": "Telugu",
        "duration": "2h 18m",
        "rating": "8.4",
        "description": (
            "Presented by Sukumar Writings and produced by Bunny Vas, with music by Suresh Bobbili."
        ),
        "release_date": "2026-09-18",
        "poster_url": "/static/images/posters/idupu kayitham.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-MAATRUBHUMI",
        "movie_name": "Maatrubhumi",
        "genre": "Action",
        "language": "Hindi",
        "duration": "2h 30m",
        "rating": "8.6",
        "description": (
            "May War Rest in Peace — an intense war action drama set in unforgiving mountain terrain."
        ),
        "release_date": "2026-08-14",
        "poster_url": "/static/images/posters/maatrubhumi.jpeg",
        "ticket_price": 200,
        "is_active": True,
    },
    {
        "movie_id": "MOV-SUMMER-HOLIDAYS",
        "movie_name": "Summer Holidays",
        "genre": "Drama",
        "language": "Telugu",
        "duration": "2h 10m",
        "rating": "8.3",
        "description": (
            "A nostalgic coming-of-age musical by Sinjith Yerramilli, produced by Dheeraj Mogilineni."
        ),
        "release_date": "2026-11-05",
        "poster_url": "/static/images/posters/summer holidays.jpeg",
        "ticket_price": 180,
        "is_active": True,
    },
    {
        "movie_id": "MOV-VRUSHAKARMA",
        "movie_name": "Vrushakarma",
        "genre": "Action",
        "language": "Telugu",
        "duration": "2h 25m",
        "rating": "8.5",
        "description": (
            "Presented by SVCC and Sukumar Writings, directed by Karthik Dandu and produced by BVSN Prasad."
        ),
        "release_date": "2026-10-16",
        "poster_url": "/static/images/posters/vrushakarma.jpeg",
        "ticket_price": 220,
        "is_active": True,
    },
]

SAMPLE_THEATRES = [
    {
        "theatre_id": "THT-HYD-IMAX",
        "theatre_name": "Movie Magic IMAX Jubilee",
        "address": "Road No. 36, Jubilee Hills",
        "city": "Hyderabad",
        "location": "Jubilee Hills, Hyderabad",
    },
    {
        "theatre_id": "THT-BLR-LUXE",
        "theatre_name": "Starlight Luxe Multiplex",
        "address": "100 Feet Road, Indiranagar",
        "city": "Bengaluru",
        "location": "Indiranagar, Bengaluru",
    },
    {
        "theatre_id": "THT-MUM-ROYAL",
        "theatre_name": "Royal Velvet Cinemas",
        "address": "Linking Road, Bandra West",
        "city": "Mumbai",
        "location": "Bandra West, Mumbai",
    },
    {
        "theatre_id": "THT-CHN-PLAZA",
        "theatre_name": "Marina Grand Screens",
        "address": "Express Avenue, Royapettah",
        "city": "Chennai",
        "location": "Royapettah, Chennai",
    },
]

SAMPLE_SNACKS = [
    {
        "snack_id": "SNK-REG-POP",
        "snack_name": "Regular Popcorn",
        "category": "Popcorn",
        "price": 100,
        "description": "Freshly popped classic salted cinema popcorn.",
        "image_url": "/static/images/snacks/regular_popcorn.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-MED-POP",
        "snack_name": "Medium Popcorn",
        "category": "Popcorn",
        "price": 150,
        "description": "Generous buttery tub of freshly popped golden kernels.",
        "image_url": "/static/images/snacks/medium_popcorn.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-LRG-POP",
        "snack_name": "Large Popcorn",
        "category": "Popcorn",
        "price": 200,
        "description": "Jumbo cinema bucket loaded with crispy theatre popcorn.",
        "image_url": "/static/images/snacks/large_popcorn.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-CHS-POP",
        "snack_name": "Cheese Popcorn",
        "category": "Popcorn",
        "price": 180,
        "description": "Warm gourmet popcorn tossed in rich cheddar seasoning.",
        "image_url": "/static/images/snacks/cheese_popcorn.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-COKE",
        "snack_name": "Coke",
        "category": "Beverages",
        "price": 80,
        "description": "Chilled fountain Coca-Cola served over ice.",
        "image_url": "/static/images/snacks/coke.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-SPRITE",
        "snack_name": "Sprite",
        "category": "Beverages",
        "price": 80,
        "description": "Crisp lemon-lime sparkling refreshment.",
        "image_url": "/static/images/snacks/sprite.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-PEPSI",
        "snack_name": "Pepsi",
        "category": "Beverages",
        "price": 80,
        "description": "Ice-cold Pepsi cola in a theatre cup.",
        "image_url": "/static/images/snacks/pepsi.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-COLD-COFFEE",
        "snack_name": "Cold Coffee",
        "category": "Beverages",
        "price": 120,
        "description": "Velvety iced Arabica coffee topped with cocoa.",
        "image_url": "/static/images/snacks/cold_coffee.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-COMBO-1",
        "snack_name": "Popcorn + Coke",
        "category": "Combos",
        "price": 170,
        "description": "Regular Popcorn paired with a chilled Coke.",
        "image_url": "/static/images/snacks/popcorn_coke_combo.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-COMBO-2",
        "snack_name": "Large Popcorn + 2 Cokes",
        "category": "Combos",
        "price": 300,
        "description": "Shareable Large Popcorn bucket with two chilled Cokes.",
        "image_url": "/static/images/snacks/large_combo.svg",
        "available": True,
    },
    {
        "snack_id": "SNK-FAMILY-COMBO",
        "snack_name": "Family Combo",
        "category": "Combos",
        "price": 400,
        "description": "Two Large Popcorns, Cheese Popcorn upgrade, and four chilled beverages.",
        "image_url": "/static/images/snacks/family_combo.svg",
        "available": True,
    },
]


def _retire_legacy_sample_movies(db: DynamoDBService) -> None:
    """Safely remove or deactivate old sample movies without deleting any existing bookings."""
    for legacy_id in LEGACY_SAMPLE_MOVIE_IDS:
        legacy_movie = db.get_movie(legacy_id)
        if not legacy_movie:
            continue
        shows = db.list_shows_by_movie(legacy_id)
        has_booked_seats = False
        for sh in shows:
            seats = db.get_seats_for_show(sh["show_id"])
            if any(s.get("status") == "BOOKED" for s in seats):
                has_booked_seats = True
                break
        if has_booked_seats:
            db.put_movie({**legacy_movie, "is_active": False})
        else:
            for sh in shows:
                db.delete_seats_for_show(sh["show_id"])
                db.delete_show(sh["show_id"])
            db.delete_movie(legacy_id)


def seed_sample_data(db: DynamoDBService | None = None) -> dict[str, int]:
    """Idempotently populate movies, theatres, snacks, shows, and seat grids."""
    db = db or DynamoDBService()
    ensure_tables_exist(db.client)

    _retire_legacy_sample_movies(db)

    existing_movies = {m["movie_id"]: m for m in db.list_movies(include_inactive=True)}
    existing_names = {m.get("movie_name", "").strip().lower() for m in existing_movies.values()}
    legacy_svg_posters = {
        "/static/images/posters/pushpa_2.svg",
        "/static/images/posters/kalki_2898_ad.svg",
        "/static/images/posters/devara.svg",
        "/static/images/posters/game_changer.svg",
        "/static/images/posters/hanu_man.svg",
        "/static/images/posters/salaar.svg",
        "/static/images/posters/rrr.svg",
        "/static/images/posters/baahubali_2.svg",
        "/static/images/posters/hi_nanna.svg",
        "/static/images/posters/arjun_reddy.svg",
    }
    for movie in SAMPLE_MOVIES:
        if movie["movie_id"] in existing_movies:
            cur = existing_movies[movie["movie_id"]]
            if cur.get("poster_url") in legacy_svg_posters and cur.get("poster_url") != movie["poster_url"]:
                db.put_movie({**cur, "poster_url": movie["poster_url"]})
        elif movie["movie_name"].strip().lower() not in existing_names:
            db.put_movie(movie)

    for theatre in SAMPLE_THEATRES:
        db.put_theatre(theatre)

    existing_snacks = {s["snack_id"] for s in db.list_snacks()}
    for snack in SAMPLE_SNACKS:
        if snack["snack_id"] not in existing_snacks:
            db.put_snack(snack)

    today = date.today()
    show_dates = [
        today.isoformat(),
        (today + timedelta(days=1)).isoformat(),
        (today + timedelta(days=2)).isoformat(),
    ]
    show_times = ["10:30 AM", "02:15 PM", "06:30 PM", "09:45 PM"]

    existing_shows = {s["show_id"] for s in db.list_all_shows()}
    shows_created = 0

    for m_idx, movie in enumerate(SAMPLE_MOVIES):
        ticket_price = int(movie.get("ticket_price", Config.DEFAULT_TICKET_PRICE))
        for t_idx, theatre in enumerate(SAMPLE_THEATRES):
            # 2 showtimes at first 2 theatres, 1 showtime at the other 2 (6 shows per movie)
            slots = 2 if t_idx < 2 else 1
            for slot in range(slots):
                d_str = show_dates[(m_idx + slot) % len(show_dates)]
                time_str = show_times[(m_idx + t_idx + slot) % len(show_times)]
                show_id = f"SHW-{movie['movie_id'][4:]}-{theatre['theatre_id'][4:7]}-{slot + 1}".upper()
                if show_id in existing_shows:
                    continue
                show_item = {
                    "show_id": show_id,
                    "movie_id": movie["movie_id"],
                    "theatre_id": theatre["theatre_id"],
                    "show_date": d_str,
                    "show_time": time_str,
                    "ticket_price": ticket_price,
                    "total_seats": 60,
                }
                db.put_show(show_item)
                db.initialize_seats_for_show(show_id, 60)
                shows_created += 1

    summary = {
        "movies": len(SAMPLE_MOVIES),
        "theatres": len(SAMPLE_THEATRES),
        "snacks": len(SAMPLE_SNACKS),
        "shows_created": shows_created,
    }
    logger.info("Sample data seeded: %s", summary)
    return summary


if __name__ == "__main__":
    result = seed_sample_data()
    print(f"Sample data insertion complete: {result}")
