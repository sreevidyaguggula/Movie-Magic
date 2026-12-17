"""Movie Magic - Smart Movie Ticket Booking System Flask Application."""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from botocore.exceptions import BotoCoreError, ClientError
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.utils import secure_filename

from config import Config
from services.auth_service import (
    EMAIL_REGEX,
    AuthError,
    AuthService,
    admin_required,
    login_required,
    set_user_session,
)
from services.booking_service import BookingError, BookingService
from services.dynamodb_service import DynamoDBService, is_demo_mode
from services.sns_service import SNSService

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

csrf = CSRFProtect()


def _is_safe_redirect(target: str | None) -> bool:
    """Allow only local relative redirect paths to prevent open-redirect vulnerabilities."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//")


ALLOWED_POSTER_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}


def _is_valid_poster_url(url: str) -> bool:
    """Validate poster URLs (relative /static/ paths or http/https URLs)."""
    if not url:
        return False
    if url.startswith("/static/"):
        return True
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _save_uploaded_poster(file_storage, app_root: str) -> str | None:
    """Save an uploaded movie poster image under static/uploads/posters/ and return its URL."""
    if not file_storage or not file_storage.filename:
        return None
    filename = secure_filename(file_storage.filename)
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_POSTER_EXTENSIONS:
        raise ValueError("Poster file must be PNG, JPG, JPEG, WEBP, or SVG.")
    upload_dir = Path(app_root) / "static" / "uploads" / "posters"
    upload_dir.mkdir(parents=True, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex[:10]}_{filename}"
    dest = upload_dir / unique_name
    file_storage.save(str(dest))
    return f"/static/uploads/posters/{unique_name}"


def _enrich_movies_with_shows(movies_list: list[dict[str, Any]], db: DynamoDBService) -> list[dict[str, Any]]:
    """Attach available theatres, show timings, ticket price, and first show ID to movie cards."""
    theatres_map = {t["theatre_id"]: t for t in db.list_theatres()}
    enriched: list[dict[str, Any]] = []
    for mv in movies_list:
        shows = db.list_shows_by_movie(mv["movie_id"])
        shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
        theatre_names: list[str] = []
        seen_theatres: set[str] = set()
        timings: list[str] = []
        seen_timings: set[str] = set()
        prices: list[int] = []
        for sh in shows:
            th = theatres_map.get(sh.get("theatre_id", ""))
            if th and th["theatre_name"] not in seen_theatres:
                seen_theatres.add(th["theatre_name"])
                theatre_names.append(th["theatre_name"])
            tm = sh.get("show_time", "")
            if tm and tm not in seen_timings:
                seen_timings.add(tm)
                timings.append(tm)
            if sh.get("ticket_price") is not None:
                prices.append(int(sh["ticket_price"]))
        default_price = int(mv.get("ticket_price") or Config.DEFAULT_TICKET_PRICE)
        enriched.append(
            {
                **mv,
                "available_theatres": theatre_names,
                "show_timings": timings,
                "display_price": min(prices) if prices else default_price,
                "first_show_id": shows[0]["show_id"] if shows else "",
            }
        )
    return enriched


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Application factory for Movie Magic."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    csrf.init_app(app)

    # Initialize AWS service wrappers
    demo_mode = is_demo_mode() and not app.config.get("TESTING")
    db = DynamoDBService()
    sns = SNSService()
    auth_service = AuthService(db)
    booking_service = BookingService(db, sns)

    # In local demo mode, ensure mock tables, mock SNS topic, sample data & demo admin exist
    if demo_mode:
        from dynamodb_setup import ensure_tables_exist
        from sample_data import seed_sample_data

        ensure_tables_exist(db.client)
        seed_sample_data(db)
        if not sns.topic_arn:
            topic = sns.client.create_topic(Name="MovieMagicNotifications")
            sns.topic_arn = topic["TopicArn"]
        if not db.get_user_by_email("admin@moviemagic.local"):
            auth_service.create_admin_user(
                name="Movie Magic Admin",
                email="admin@moviemagic.local",
                phone="9999999999",
                password=os.environ.get("DEMO_ADMIN_PASSWORD", "Admin@12345"),
            )

    # Expose services cleanly on app.extensions for testability
    app.extensions["db"] = db
    app.extensions["sns"] = sns
    app.extensions["auth"] = auth_service
    app.extensions["booking"] = booking_service

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    def _get_cart_dict() -> dict[str, int]:
        raw = session.get("snack_cart", {})
        if not isinstance(raw, dict):
            return {}
        clean: dict[str, int] = {}
        for sid, qty in raw.items():
            try:
                q = int(qty)
                if q > 0:
                    clean[str(sid)] = q
            except (TypeError, ValueError):
                continue
        return clean

    def _build_cart_summary() -> dict[str, Any]:
        cart = _get_cart_dict()
        items: list[dict[str, Any]] = []
        total_qty = 0
        total_amount = 0
        for sid, qty in cart.items():
            snack = db.get_snack(sid)
            if not snack or not snack.get("available", True):
                continue
            unit_price = int(snack["price"])
            subtotal = unit_price * qty
            total_qty += qty
            total_amount += subtotal
            items.append(
                {
                    "snack_id": snack["snack_id"],
                    "snack_name": snack["snack_name"],
                    "category": snack.get("category", ""),
                    "image_url": snack.get("image_url", ""),
                    "unit_price": unit_price,
                    "quantity": qty,
                    "subtotal": subtotal,
                }
            )
        return {"items": items, "total_qty": total_qty, "total_amount": total_amount}

    @app.context_processor
    def inject_globals():
        cart_summary = _build_cart_summary()
        return {
            "current_user": {
                "user_id": session.get("user_id"),
                "name": session.get("user_name"),
                "email": session.get("user_email"),
                "role": session.get("user_role"),
            }
            if session.get("user_id")
            else None,
            "aws_region": Config.AWS_REGION,
            "demo_mode": demo_mode,
            "snack_cart_count": cart_summary["total_qty"],
            "snack_cart_total": cart_summary["total_amount"],
        }

    # ==================== HEALTH CHECK ====================

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "service": "Movie Magic"}), 200

    # ==================== CUSTOMER PAGES ====================

    @app.route("/")
    def index():
        movies = db.list_movies()
        movies.sort(key=lambda m: float(m.get("rating", 0) or 0), reverse=True)
        featured_movies = _enrich_movies_with_shows(movies[:3], db)
        popular_movies = _enrich_movies_with_shows(movies, db)
        theatres = db.list_theatres()
        cities = sorted({t.get("city", "") for t in theatres if t.get("city")})
        genres = sorted({m.get("genre", "") for m in movies if m.get("genre")})
        languages = sorted({m.get("language", "") for m in movies if m.get("language")})
        return render_template(
            "index.html",
            featured_movies=featured_movies,
            popular_movies=popular_movies,
            cities=cities,
            genres=genres,
            languages=languages,
        )

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if session.get("user_id"):
            return redirect(url_for("index"))

        if request.method == "POST":
            try:
                user = auth_service.register_customer(
                    name=request.form.get("name", ""),
                    email=request.form.get("email", ""),
                    phone=request.form.get("phone", ""),
                    password=request.form.get("password", ""),
                    confirm_password=request.form.get("confirm_password", ""),
                )
                set_user_session(user)
                flash(f"Welcome to Movie Magic, {user['name']}! Your account is ready.", "success")
                return redirect(url_for("movies"))
            except AuthError as exc:
                flash(str(exc), "danger")
            except (ClientError, BotoCoreError) as exc:
                logger.error("DynamoDB error during registration: %s", exc)
                flash("Unable to create account right now. Please try again later.", "danger")

        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("user_id"):
            if session.get("user_role") == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("movies"))

        next_url = request.args.get("next") or request.form.get("next") or ""

        if request.method == "POST":
            try:
                user = auth_service.authenticate(
                    email=request.form.get("email", ""),
                    password=request.form.get("password", ""),
                    required_role="customer",
                )
                set_user_session(user)
                flash(f"Welcome back, {user['name']}!", "success")
                if _is_safe_redirect(next_url):
                    return redirect(next_url)
                return redirect(url_for("movies"))
            except AuthError as exc:
                flash(str(exc), "danger")
            except (ClientError, BotoCoreError) as exc:
                logger.error("DynamoDB error during login: %s", exc)
                flash("Authentication service temporarily unavailable.", "danger")

        return render_template("login.html", next_url=next_url)

    @app.route("/logout", methods=["POST"])
    def logout():
        was_admin = session.get("user_role") == "admin"
        session.clear()
        flash("You have been logged out safely.", "info")
        return redirect(url_for("admin_login" if was_admin else "index"))

    @app.route("/movies")
    def movies():
        q = request.args.get("q", "").strip()
        genre = request.args.get("genre", "").strip()
        language = request.args.get("language", "").strip()
        location = request.args.get("location", "").strip()

        all_movies = db.list_movies()
        all_theatres = db.list_theatres()

        available_genres = sorted({m.get("genre", "") for m in all_movies if m.get("genre")})
        available_languages = sorted({m.get("language", "") for m in all_movies if m.get("language")})
        available_cities = sorted({t.get("city", "") for t in all_theatres if t.get("city")})

        # Use DynamoDB GSIs when genre or language filter is supplied
        filtered = db.list_movies(genre=genre, language=language) if (genre or language) else list(all_movies)

        # If location/city is supplied, query theatres in that city and match movies with shows there
        if location:
            city_theatres = db.list_theatres(city=location)
            if not city_theatres:
                city_theatres = [
                    t
                    for t in all_theatres
                    if location.lower() in t.get("city", "").lower()
                    or location.lower() in t.get("location", "").lower()
                ]
            movie_ids_in_city: set[str] = set()
            for th in city_theatres:
                for sh in db.list_shows_by_theatre(th["theatre_id"]):
                    movie_ids_in_city.add(sh["movie_id"])
            filtered = [m for m in filtered if m["movie_id"] in movie_ids_in_city]

        if q:
            q_low = q.lower()
            filtered = [
                m
                for m in filtered
                if q_low in m.get("movie_name", "").lower()
                or q_low in m.get("genre", "").lower()
                or q_low in m.get("language", "").lower()
                or q_low in m.get("description", "").lower()
            ]

        filtered.sort(key=lambda m: float(m.get("rating", 0) or 0), reverse=True)
        enriched_filtered = _enrich_movies_with_shows(filtered, db)
        return render_template(
            "movies.html",
            movies=enriched_filtered,
            q=q,
            selected_genre=genre,
            selected_language=language,
            selected_location=location,
            genres=available_genres,
            languages=available_languages,
            cities=available_cities,
        )

    @app.route("/movies/<movie_id>")
    def movie_details(movie_id: str):
        movie = db.get_movie(movie_id)
        if not movie:
            abort(404)

        shows = db.list_shows_by_movie(movie_id)
        theatres_map = {t["theatre_id"]: t for t in db.list_theatres()}

        selected_date = request.args.get("date", "").strip()
        available_dates = sorted({s.get("show_date", "") for s in shows if s.get("show_date")})

        if selected_date:
            shows = [s for s in shows if s.get("show_date") == selected_date]

        grouped_theatres: dict[str, dict[str, Any]] = {}
        for show in shows:
            theatre = theatres_map.get(show["theatre_id"])
            if not theatre:
                continue
            seats = db.get_seats_for_show(show["show_id"])
            avail_count = sum(1 for seat in seats if seat.get("status") == "AVAILABLE")
            show_enriched = {**show, "available_seats": avail_count}
            tid = theatre["theatre_id"]
            if tid not in grouped_theatres:
                grouped_theatres[tid] = {"theatre": theatre, "shows": []}
            grouped_theatres[tid]["shows"].append(show_enriched)

        for entry in grouped_theatres.values():
            entry["shows"].sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))

        return render_template(
            "movie_details.html",
            movie=movie,
            grouped_theatres=list(grouped_theatres.values()),
            available_dates=available_dates,
            selected_date=selected_date,
        )

    @app.route("/theatres")
    def theatres():
        city = request.args.get("city", "").strip()
        movie_id = request.args.get("movie_id", "").strip()

        all_theatres = db.list_theatres()
        cities = sorted({t.get("city", "") for t in all_theatres if t.get("city")})
        filtered_theatres = db.list_theatres(city=city) if city else all_theatres

        movies_map = {m["movie_id"]: m for m in db.list_movies()}
        theatre_cards: list[dict[str, Any]] = []

        for th in filtered_theatres:
            th_shows = db.list_shows_by_theatre(th["theatre_id"])
            if movie_id:
                th_shows = [s for s in th_shows if s["movie_id"] == movie_id]
            enriched_shows: list[dict[str, Any]] = []
            for sh in th_shows:
                mv = movies_map.get(sh["movie_id"])
                if not mv:
                    continue
                seats = db.get_seats_for_show(sh["show_id"])
                avail_count = sum(1 for seat in seats if seat.get("status") == "AVAILABLE")
                enriched_shows.append(
                    {
                        **sh,
                        "movie_name": mv["movie_name"],
                        "movie_language": mv["language"],
                        "available_seats": avail_count,
                    }
                )
            enriched_shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            theatre_cards.append({"theatre": th, "shows": enriched_shows})

        return render_template(
            "theatres.html",
            theatre_cards=theatre_cards,
            cities=cities,
            selected_city=city,
            selected_movie_id=movie_id,
            movies_list=list(movies_map.values()),
        )

    @app.route("/seats/<show_id>")
    def seats(show_id: str):
        show = db.get_show(show_id)
        if not show:
            abort(404)

        movie = db.get_movie(show["movie_id"])
        theatre = db.get_theatre(show["theatre_id"])
        if not movie or not theatre:
            abort(404)

        raw_seats = booking_service.sort_seats(db.get_seats_for_show(show_id))
        rows: dict[str, list[dict[str, Any]]] = {}
        for seat in raw_seats:
            row_letter = "".join(ch for ch in seat["seat_id"] if ch.isalpha()) or "A"
            rows.setdefault(row_letter, []).append(seat)

        available_count = sum(1 for s in raw_seats if s.get("status") == "AVAILABLE")
        snacks_list = db.list_snacks(available_only=True)
        snack_cart = _build_cart_summary()
        return render_template(
            "seats.html",
            show=show,
            movie=movie,
            theatre=theatre,
            seat_rows=rows,
            available_count=available_count,
            snacks=snacks_list,
            snack_cart=snack_cart,
        )

    @app.route("/book/<show_id>", methods=["POST"])
    def book_tickets(show_id: str):
        if session.get("user_role") == "admin":
            flash("Please log in with a customer account or book as a guest.", "warning")
            return redirect(url_for("seats", show_id=show_id))

        is_guest = False
        if session.get("user_id"):
            user = db.get_user_by_id(session["user_id"])
            if not user:
                session.clear()
                flash("Session expired. Please log in again.", "warning")
                return redirect(url_for("login"))
            override_name = " ".join(request.form.get("customer_name", "").strip().split())
            override_email = request.form.get("customer_email", "").strip().lower()
            if override_name and len(override_name) >= 2:
                user = {**user, "name": override_name}
            if override_email and EMAIL_REGEX.match(override_email):
                user = {**user, "email": override_email}
        else:
            guest_name = " ".join(request.form.get("customer_name", "").strip().split())
            guest_email = request.form.get("customer_email", "").strip().lower()
            if len(guest_name) < 2 or len(guest_name) > 80:
                flash("Please enter your full name (2 to 80 characters) to confirm booking.", "danger")
                return redirect(url_for("seats", show_id=show_id))
            if not EMAIL_REGEX.match(guest_email):
                flash("Please enter a valid email address for booking confirmation.", "danger")
                return redirect(url_for("seats", show_id=show_id))
            is_guest = True
            user = {
                "user_id": f"GUEST-{uuid.uuid4().hex[:10].upper()}",
                "name": guest_name,
                "email": guest_email,
            }

        raw_seats_csv = request.form.get("selected_seats", "")
        raw_seats = [s.strip() for s in raw_seats_csv.split(",") if s.strip()]
        payment_method = request.form.get("payment_method", "UPI")

        snack_cart = _get_cart_dict()
        raw_snack_json = request.form.get("snack_cart_json", "").strip()
        if raw_snack_json:
            try:
                parsed_snacks = json.loads(raw_snack_json)
                if isinstance(parsed_snacks, dict):
                    snack_cart = parsed_snacks
            except ValueError:
                pass

        try:
            booking, sns_result = booking_service.create_booking(
                user=user,
                show_id=show_id,
                raw_seats=raw_seats,
                payment_method=payment_method,
                snack_cart=snack_cart,
            )
            session.pop("snack_cart", None)
            if is_guest:
                guest_bookings = list(session.get("guest_bookings", []))
                guest_bookings.append(booking["booking_id"])
                session["guest_bookings"] = guest_bookings[-20:]
            session[f"sns_{booking['booking_id']}"] = bool(sns_result.get("sent"))
            flash("Booking confirmed! Enjoy your movie.", "success")
            return redirect(url_for("confirmation", booking_id=booking["booking_id"]))
        except BookingError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("seats", show_id=show_id))
        except (ClientError, BotoCoreError) as exc:
            logger.error("Unexpected DynamoDB error during booking: %s", exc)
            flash("Booking service encountered a database error. Please try again.", "danger")
            return redirect(url_for("seats", show_id=show_id))

    @app.route("/confirmation/<booking_id>")
    def confirmation(booking_id: str):
        booking = db.get_booking(booking_id)
        if not booking:
            abort(404)

        is_owner = bool(session.get("user_id") and booking.get("user_id") == session.get("user_id"))
        is_guest_owner = booking_id in session.get("guest_bookings", [])
        is_admin = session.get("user_role") == "admin"
        if not is_owner and not is_guest_owner and not is_admin:
            abort(403)

        email_sent = session.pop(f"sns_{booking_id}", False)
        return render_template("confirmation.html", booking=booking, email_sent=email_sent)

    @app.route("/my-bookings")
    @login_required
    def my_bookings():
        bookings = db.list_bookings_by_user(session["user_id"])
        snack_orders = db.list_snack_orders_by_user(session["user_id"])
        return render_template("my_bookings.html", bookings=bookings, snack_orders=snack_orders)

    # ==================== SNACKS & CART ====================

    @app.route("/snacks")
    def snacks():
        selected_category = request.args.get("category", "").strip()
        all_snacks = db.list_snacks(category=selected_category if selected_category in {"Popcorn", "Beverages", "Combos"} else "")
        grouped = {"Popcorn": [], "Beverages": [], "Combos": [], "Other": []}
        for item in all_snacks:
            cat = item.get("category", "Other")
            if cat in grouped:
                grouped[cat].append(item)
            else:
                grouped["Other"].append(item)

        cart = _build_cart_summary()
        theatres_list = db.list_theatres()
        return render_template(
            "snacks.html",
            grouped_snacks=grouped,
            selected_category=selected_category,
            cart=cart,
            theatres=theatres_list,
        )

    @app.route("/cart/add", methods=["POST"])
    def cart_add():
        payload = request.get_json(silent=True) if request.is_json else request.form
        snack_id = str(payload.get("snack_id", "")).strip()
        try:
            delta = int(payload.get("quantity", 1))
        except (TypeError, ValueError):
            delta = 1

        snack = db.get_snack(snack_id)
        if not snack or not snack.get("available", True):
            if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"ok": False, "error": "Snack item is currently unavailable."}), 400
            flash("Snack item is currently unavailable.", "warning")
            return redirect(url_for("snacks"))

        cart = _get_cart_dict()
        new_qty = min(20, max(0, cart.get(snack_id, 0) + max(1, delta)))
        cart[snack_id] = new_qty
        session["snack_cart"] = cart
        summary = _build_cart_summary()

        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": True, "cart": summary}), 200
        flash(f"Added {snack['snack_name']} to snack cart.", "success")
        next_target = payload.get("next")
        return redirect(next_target if _is_safe_redirect(next_target) else url_for("snacks"))

    @app.route("/cart/update", methods=["POST"])
    def cart_update():
        payload = request.get_json(silent=True) if request.is_json else request.form
        snack_id = str(payload.get("snack_id", "")).strip()
        cart = _get_cart_dict()

        if "delta" in payload:
            try:
                delta = int(payload.get("delta", 0))
            except (TypeError, ValueError):
                delta = 0
            new_qty = cart.get(snack_id, 0) + delta
        else:
            try:
                new_qty = int(payload.get("quantity", 0))
            except (TypeError, ValueError):
                new_qty = 0

        if new_qty <= 0:
            cart.pop(snack_id, None)
        else:
            snack = db.get_snack(snack_id)
            if not snack or not snack.get("available", True):
                cart.pop(snack_id, None)
            else:
                cart[snack_id] = min(20, new_qty)

        session["snack_cart"] = cart
        summary = _build_cart_summary()

        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": True, "cart": summary}), 200
        next_target = payload.get("next")
        return redirect(next_target if _is_safe_redirect(next_target) else url_for("snacks"))

    @app.route("/cart/remove", methods=["POST"])
    def cart_remove():
        payload = request.get_json(silent=True) if request.is_json else request.form
        snack_id = str(payload.get("snack_id", "")).strip()
        cart = _get_cart_dict()
        cart.pop(snack_id, None)
        session["snack_cart"] = cart
        summary = _build_cart_summary()

        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": True, "cart": summary}), 200
        next_target = payload.get("next")
        return redirect(next_target if _is_safe_redirect(next_target) else url_for("snacks"))

    @app.route("/cart/clear", methods=["POST"])
    def cart_clear():
        session.pop("snack_cart", None)
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": True, "cart": {"items": [], "total_qty": 0, "total_amount": 0}}), 200
        return redirect(url_for("snacks"))

    @app.route("/snacks/checkout", methods=["POST"])
    def snacks_checkout():
        if session.get("user_role") == "admin":
            flash("Please sign in with a customer account or order as a guest.", "warning")
            return redirect(url_for("snacks"))

        is_guest = False
        if session.get("user_id"):
            user = db.get_user_by_id(session["user_id"])
            if not user:
                session.clear()
                flash("Session expired. Please log in again.", "warning")
                return redirect(url_for("login"))
            override_name = " ".join(request.form.get("customer_name", "").strip().split())
            override_email = request.form.get("customer_email", "").strip().lower()
            if override_name and len(override_name) >= 2:
                user = {**user, "name": override_name}
            if override_email and EMAIL_REGEX.match(override_email):
                user = {**user, "email": override_email}
        else:
            guest_name = " ".join(request.form.get("customer_name", "").strip().split())
            guest_email = request.form.get("customer_email", "").strip().lower()
            if len(guest_name) < 2 or len(guest_name) > 80:
                flash("Please enter your full name (2 to 80 characters) to complete snack order.", "danger")
                return redirect(url_for("snacks"))
            if not EMAIL_REGEX.match(guest_email):
                flash("Please enter a valid email address to complete snack order.", "danger")
                return redirect(url_for("snacks"))
            is_guest = True
            user = {
                "user_id": f"GUEST-{uuid.uuid4().hex[:10].upper()}",
                "name": guest_name,
                "email": guest_email,
            }

        payment_method = request.form.get("payment_method", "UPI")
        theatre_name = request.form.get("theatre_name", "Concession Counter").strip()
        snack_cart = _get_cart_dict()

        try:
            order = booking_service.create_standalone_snack_order(
                user=user,
                snack_cart=snack_cart,
                payment_method=payment_method,
                theatre_name=theatre_name,
            )
            session.pop("snack_cart", None)
            if is_guest:
                guest_orders = list(session.get("guest_snack_orders", []))
                guest_orders.append(order["order_id"])
                session["guest_snack_orders"] = guest_orders[-20:]
            flash("Snack order confirmed! Show your Order ID at the concession counter.", "success")
            return redirect(url_for("snack_order_confirmation", order_id=order["order_id"]))
        except BookingError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("snacks"))
        except (ClientError, BotoCoreError) as exc:
            logger.error("DynamoDB error during snack checkout: %s", exc)
            flash("Unable to save snack order right now. Please try again.", "danger")
            return redirect(url_for("snacks"))

    @app.route("/snacks/order/<order_id>")
    def snack_order_confirmation(order_id: str):
        order = db.get_snack_order(order_id)
        if not order:
            abort(404)
        is_owner = bool(session.get("user_id") and order.get("user_id") == session.get("user_id"))
        is_guest_owner = order_id in session.get("guest_snack_orders", [])
        is_admin = session.get("user_role") == "admin"
        if not is_owner and not is_guest_owner and not is_admin:
            abort(403)
        return render_template("snack_confirmation.html", order=order)

    @app.route("/about")
    def about():
        return render_template("about.html")

    @app.route("/contact", methods=["GET", "POST"])
    def contact():
        if request.method == "POST":
            name = " ".join(request.form.get("name", "").strip().split())
            email = request.form.get("email", "").strip()
            subject = " ".join(request.form.get("subject", "").strip().split())
            message = request.form.get("message", "").strip()

            if len(name) < 2 or not EMAIL_REGEX.match(email) or len(subject) < 3 or len(message) < 10:
                flash("Please complete all fields with a valid email and message (min 10 chars).", "danger")
            else:
                sns.send_contact_notification(name, email, subject, message)
                flash("Thank you for reaching out! Our Movie Magic support team has received your message.", "success")
                return redirect(url_for("contact"))

        return render_template("contact.html")

    # ==================== ADMIN PAGES ====================

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if session.get("user_id") and session.get("user_role") == "admin":
            return redirect(url_for("admin_dashboard"))

        if request.method == "POST":
            try:
                user = auth_service.authenticate(
                    email=request.form.get("email", ""),
                    password=request.form.get("password", ""),
                    required_role="admin",
                )
                set_user_session(user)
                flash(f"Signed in to Admin Console as {user['name']}.", "success")
                return redirect(url_for("admin_dashboard"))
            except AuthError as exc:
                flash(str(exc), "danger")
            except (ClientError, BotoCoreError) as exc:
                logger.error("DynamoDB error during admin login: %s", exc)
                flash("Unable to authenticate right now.", "danger")

        return render_template("admin_login.html")

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        movies_list = db.list_movies()
        theatres_list = db.list_theatres()
        bookings_list = db.list_all_bookings()
        snacks_list = db.list_snacks()
        snack_orders = db.list_all_snack_orders()
        total_customers = db.count_users_by_role("customer")

        confirmed_revenue = sum(
            int(b.get("total_amount", 0))
            for b in bookings_list
            if b.get("booking_status") == "CONFIRMED"
        )
        standalone_snack_revenue = sum(
            int(o.get("total_amount", 0))
            for o in snack_orders
            if o.get("booking_id") == "STANDALONE" and o.get("order_status") == "CONFIRMED"
        )

        stats = {
            "total_movies": len(movies_list),
            "total_theatres": len(theatres_list),
            "total_bookings": len(bookings_list),
            "total_users": total_customers,
            "total_snacks": len(snacks_list),
            "total_snack_orders": len(snack_orders),
            "confirmed_revenue": confirmed_revenue + standalone_snack_revenue,
        }
        return render_template(
            "admin_dashboard.html",
            stats=stats,
            recent_bookings=bookings_list[:8],
        )

    @app.route("/admin/movies", methods=["GET", "POST"])
    @admin_required
    def manage_movies():
        if request.method == "POST":
            movie_name = " ".join(request.form.get("movie_name", "").strip().split())
            genre = request.form.get("genre", "").strip()
            language = request.form.get("language", "").strip()
            duration = request.form.get("duration", "").strip()
            rating = request.form.get("rating", "").strip()
            description = request.form.get("description", "").strip()
            release_date = request.form.get("release_date", "").strip()
            poster_url = request.form.get("poster_url", "").strip()
            is_active = request.form.get("is_active", "on") == "on"
            try:
                ticket_price = int(request.form.get("ticket_price", str(Config.DEFAULT_TICKET_PRICE)))
            except ValueError:
                ticket_price = Config.DEFAULT_TICKET_PRICE

            try:
                uploaded_url = _save_uploaded_poster(request.files.get("poster_file"), app.root_path)
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("manage_movies"))

            final_poster = uploaded_url or poster_url

            if not all([movie_name, genre, language, duration, rating, description, release_date]):
                flash("All movie fields are required.", "danger")
            elif ticket_price < 50 or ticket_price > 5000:
                flash("Ticket price must be between ₹50 and ₹5000.", "danger")
            elif not _is_valid_poster_url(final_poster):
                flash("Please upload a poster image or provide a valid poster URL (/static/, http://, or https://).", "danger")
            else:
                movie_id = f"MOV-{uuid.uuid4().hex[:8].upper()}"
                db.put_movie(
                    {
                        "movie_id": movie_id,
                        "movie_name": movie_name,
                        "genre": genre,
                        "language": language,
                        "duration": duration,
                        "rating": rating,
                        "description": description,
                        "release_date": release_date,
                        "poster_url": final_poster,
                        "ticket_price": ticket_price,
                        "is_active": is_active,
                    }
                )
                flash(f"Added movie '{movie_name}' successfully.", "success")
                return redirect(url_for("manage_movies"))

        movies_list = db.list_movies(include_inactive=True)
        movies_list.sort(key=lambda m: m.get("release_date", ""), reverse=True)
        return render_template("manage_movies.html", movies=movies_list)

    @app.route("/admin/movies/<movie_id>/edit", methods=["POST"])
    @admin_required
    def edit_movie(movie_id: str):
        existing = db.get_movie(movie_id)
        if not existing:
            abort(404)

        movie_name = " ".join(request.form.get("movie_name", "").strip().split())
        genre = request.form.get("genre", "").strip()
        language = request.form.get("language", "").strip()
        duration = request.form.get("duration", "").strip()
        rating = request.form.get("rating", "").strip()
        description = request.form.get("description", "").strip()
        release_date = request.form.get("release_date", "").strip()
        poster_url = request.form.get("poster_url", "").strip()
        is_active = request.form.get("is_active") == "on" if "is_active_present" in request.form else existing.get("is_active", True)
        sync_prices = request.form.get("sync_show_prices") == "on"
        try:
            ticket_price = int(request.form.get("ticket_price", str(existing.get("ticket_price", Config.DEFAULT_TICKET_PRICE))))
        except ValueError:
            ticket_price = int(existing.get("ticket_price", Config.DEFAULT_TICKET_PRICE))

        try:
            uploaded_url = _save_uploaded_poster(request.files.get("poster_file"), app.root_path)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("manage_movies"))

        final_poster = uploaded_url or poster_url or existing.get("poster_url", "")

        if not all([movie_name, genre, language, duration, rating, description, release_date]) or ticket_price < 50 or ticket_price > 5000 or not _is_valid_poster_url(final_poster):
            flash("Invalid movie details provided.", "danger")
            return redirect(url_for("manage_movies"))

        db.put_movie(
            {
                "movie_id": movie_id,
                "movie_name": movie_name,
                "genre": genre,
                "language": language,
                "duration": duration,
                "rating": rating,
                "description": description,
                "release_date": release_date,
                "poster_url": final_poster,
                "ticket_price": ticket_price,
                "is_active": is_active,
            }
        )
        if sync_prices:
            updated_shows = db.update_shows_ticket_price_for_movie(movie_id, ticket_price)
            flash(f"Updated '{movie_name}' and synced ₹{ticket_price} across {updated_shows} show(s).", "success")
        else:
            flash(f"Updated '{movie_name}'.", "success")
        return redirect(url_for("manage_movies"))

    @app.route("/admin/movies/<movie_id>/toggle", methods=["POST"])
    @admin_required
    def toggle_movie(movie_id: str):
        existing = db.get_movie(movie_id)
        if not existing:
            abort(404)
        new_state = not bool(existing.get("is_active", True))
        db.put_movie({**existing, "is_active": new_state})
        status_label = "Activated" if new_state else "Deactivated"
        flash(f"{status_label} '{existing['movie_name']}'.", "info")
        return redirect(url_for("manage_movies"))

    @app.route("/admin/movies/<movie_id>/delete", methods=["POST"])
    @admin_required
    def delete_movie(movie_id: str):
        linked_shows = db.list_shows_by_movie(movie_id)
        if linked_shows:
            flash("Cannot delete movie while active shows exist. Delete its shows first.", "warning")
            return redirect(url_for("manage_movies"))
        db.delete_movie(movie_id)
        flash("Movie deleted successfully.", "info")
        return redirect(url_for("manage_movies"))

    @app.route("/admin/theatres", methods=["GET", "POST"])
    @admin_required
    def manage_theatres():
        if request.method == "POST":
            theatre_name = " ".join(request.form.get("theatre_name", "").strip().split())
            address = request.form.get("address", "").strip()
            city = request.form.get("city", "").strip()
            location = request.form.get("location", "").strip()

            if not all([theatre_name, address, city, location]):
                flash("All theatre fields are required.", "danger")
            else:
                theatre_id = f"THT-{uuid.uuid4().hex[:8].upper()}"
                db.put_theatre(
                    {
                        "theatre_id": theatre_id,
                        "theatre_name": theatre_name,
                        "address": address,
                        "city": city,
                        "location": location,
                    }
                )
                flash(f"Added theatre '{theatre_name}' successfully.", "success")
                return redirect(url_for("manage_theatres"))

        theatres_list = db.list_theatres()
        return render_template("manage_theatres.html", theatres=theatres_list)

    @app.route("/admin/theatres/<theatre_id>/edit", methods=["POST"])
    @admin_required
    def edit_theatre(theatre_id: str):
        if not db.get_theatre(theatre_id):
            abort(404)

        theatre_name = " ".join(request.form.get("theatre_name", "").strip().split())
        address = request.form.get("address", "").strip()
        city = request.form.get("city", "").strip()
        location = request.form.get("location", "").strip()

        if not all([theatre_name, address, city, location]):
            flash("All theatre fields are required.", "danger")
            return redirect(url_for("manage_theatres"))

        db.put_theatre(
            {
                "theatre_id": theatre_id,
                "theatre_name": theatre_name,
                "address": address,
                "city": city,
                "location": location,
            }
        )
        flash(f"Updated theatre '{theatre_name}'.", "success")
        return redirect(url_for("manage_theatres"))

    @app.route("/admin/theatres/<theatre_id>/delete", methods=["POST"])
    @admin_required
    def delete_theatre(theatre_id: str):
        linked_shows = db.list_shows_by_theatre(theatre_id)
        if linked_shows:
            flash("Cannot delete theatre while shows are scheduled. Delete those shows first.", "warning")
            return redirect(url_for("manage_theatres"))
        db.delete_theatre(theatre_id)
        flash("Theatre deleted successfully.", "info")
        return redirect(url_for("manage_theatres"))

    @app.route("/admin/shows", methods=["GET", "POST"])
    @admin_required
    def manage_shows():
        movies_list = db.list_movies()
        theatres_list = db.list_theatres()
        movies_map = {m["movie_id"]: m for m in movies_list}
        theatres_map = {t["theatre_id"]: t for t in theatres_list}

        if request.method == "POST":
            movie_id = request.form.get("movie_id", "").strip()
            theatre_id = request.form.get("theatre_id", "").strip()
            show_date = request.form.get("show_date", "").strip()
            show_time = request.form.get("show_time", "").strip()
            try:
                ticket_price = int(request.form.get("ticket_price", "200"))
                total_seats = int(request.form.get("total_seats", "60"))
            except ValueError:
                ticket_price = 0
                total_seats = 0

            if movie_id not in movies_map or theatre_id not in theatres_map:
                flash("Please select a valid movie and theatre.", "danger")
            elif not show_date or not show_time:
                flash("Show date and time are required.", "danger")
            elif ticket_price < 50 or ticket_price > 5000:
                flash("Ticket price must be between ₹50 and ₹5000.", "danger")
            elif total_seats < 10 or total_seats > 120:
                flash("Total seats must be between 10 and 120.", "danger")
            else:
                show_id = f"SHW-{uuid.uuid4().hex[:8].upper()}"
                db.put_show(
                    {
                        "show_id": show_id,
                        "movie_id": movie_id,
                        "theatre_id": theatre_id,
                        "show_date": show_date,
                        "show_time": show_time,
                        "ticket_price": ticket_price,
                        "total_seats": total_seats,
                    }
                )
                db.initialize_seats_for_show(show_id, total_seats)
                flash("Show scheduled and seats initialized in DynamoDB.", "success")
                return redirect(url_for("manage_shows"))

        raw_shows = db.list_all_shows()
        enriched_shows = []
        for sh in raw_shows:
            seats = db.get_seats_for_show(sh["show_id"])
            avail_count = sum(1 for s in seats if s.get("status") == "AVAILABLE")
            blocked_count = sum(1 for s in seats if s.get("status") == "BLOCKED")
            booked_count = sum(1 for s in seats if s.get("status") == "BOOKED")
            enriched_shows.append(
                {
                    **sh,
                    "movie_name": movies_map.get(sh["movie_id"], {}).get("movie_name", sh["movie_id"]),
                    "theatre_name": theatres_map.get(sh["theatre_id"], {}).get("theatre_name", sh["theatre_id"]),
                    "available_count": avail_count,
                    "blocked_count": blocked_count,
                    "booked_count": booked_count,
                }
            )
        enriched_shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))

        return render_template(
            "manage_shows.html",
            shows=enriched_shows,
            movies=movies_list,
            theatres=theatres_list,
        )

    @app.route("/admin/shows/<show_id>/seats", methods=["POST"])
    @admin_required
    def admin_toggle_seat(show_id: str):
        seat_id = request.form.get("seat_id", "").strip().upper()
        action = request.form.get("action", "").strip().upper()
        if not re.match(r"^[A-Z][0-9]{1,2}$", seat_id) or action not in {"AVAILABLE", "BLOCKED"}:
            flash("Invalid seat update request.", "danger")
            return redirect(url_for("manage_shows"))
        try:
            db.update_seat_status(show_id, seat_id, action)
            flash(f"Seat {seat_id} updated to {action}.", "success")
        except ClientError:
            flash(f"Seat {seat_id} is currently BOOKED and cannot be modified directly.", "warning")
        return redirect(url_for("manage_shows"))

    @app.route("/admin/shows/<show_id>/delete", methods=["POST"])
    @admin_required
    def delete_show(show_id: str):
        seats = db.get_seats_for_show(show_id)
        if any(s.get("status") == "BOOKED" for s in seats):
            flash("Cannot delete a show that already has booked tickets.", "warning")
            return redirect(url_for("manage_shows"))
        db.delete_seats_for_show(show_id)
        db.delete_show(show_id)
        flash("Show and its seats removed.", "info")
        return redirect(url_for("manage_shows"))

    @app.route("/admin/bookings")
    @admin_required
    def manage_bookings():
        booking_id_q = request.args.get("booking_id", "").strip().upper()
        status_filter = request.args.get("status", "").strip().upper()

        if booking_id_q:
            single = db.get_booking(booking_id_q)
            bookings_list = [single] if single else []
        else:
            valid_status = status_filter if status_filter in {"CONFIRMED", "CANCELLED"} else ""
            bookings_list = db.list_all_bookings(status_filter=valid_status)

        return render_template(
            "manage_bookings.html",
            bookings=bookings_list,
            booking_id_q=booking_id_q,
            status_filter=status_filter,
        )

    @app.route("/admin/bookings/<booking_id>/cancel", methods=["POST"])
    @admin_required
    def admin_cancel_booking(booking_id: str):
        try:
            booking_service.cancel_booking(booking_id)
            flash(f"Booking {booking_id} cancelled and seats released.", "success")
        except BookingError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("manage_bookings"))

    @app.route("/admin/users")
    @admin_required
    def manage_users():
        q = request.args.get("q", "").strip().lower()
        customers = db.list_users_by_role("customer")
        if q:
            customers = [
                u
                for u in customers
                if q in u.get("name", "").lower()
                or q in u.get("email", "").lower()
                or q in u.get("phone", "").lower()
                or q in u.get("user_id", "").lower()
            ]
        return render_template("manage_users.html", users=customers, q=q)

    @app.route("/admin/snacks", methods=["GET", "POST"])
    @admin_required
    def manage_snacks():
        allowed_categories = {"Popcorn", "Beverages", "Combos"}
        if request.method == "POST":
            snack_name = " ".join(request.form.get("snack_name", "").strip().split())
            category = request.form.get("category", "").strip()
            description = request.form.get("description", "").strip()
            image_url = request.form.get("image_url", "").strip()
            available = request.form.get("available") == "on"
            try:
                price = int(request.form.get("price", "0"))
            except ValueError:
                price = 0

            if len(snack_name) < 2 or category not in allowed_categories or price < 10 or price > 5000:
                flash("Please provide a valid snack name, category, and price (₹10–₹5000).", "danger")
            elif not _is_valid_poster_url(image_url):
                flash("Snack image URL must start with /static/, http://, or https://.", "danger")
            else:
                snack_id = f"SNK-{uuid.uuid4().hex[:8].upper()}"
                db.put_snack(
                    {
                        "snack_id": snack_id,
                        "snack_name": snack_name,
                        "category": category,
                        "price": price,
                        "description": description or f"Cinema-fresh {snack_name}.",
                        "image_url": image_url,
                        "available": available,
                    }
                )
                flash(f"Added snack '{snack_name}' (₹{price}).", "success")
                return redirect(url_for("manage_snacks"))

        snacks_list = db.list_snacks()
        snack_orders = db.list_all_snack_orders()
        return render_template("manage_snacks.html", snacks=snacks_list, snack_orders=snack_orders[:20])

    @app.route("/admin/snacks/<snack_id>/edit", methods=["POST"])
    @admin_required
    def edit_snack(snack_id: str):
        existing = db.get_snack(snack_id)
        if not existing:
            abort(404)

        snack_name = " ".join(request.form.get("snack_name", "").strip().split())
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        image_url = request.form.get("image_url", "").strip()
        available = request.form.get("available") == "on"
        try:
            price = int(request.form.get("price", "0"))
        except ValueError:
            price = 0

        if len(snack_name) < 2 or category not in {"Popcorn", "Beverages", "Combos"} or price < 10 or price > 5000 or not _is_valid_poster_url(image_url):
            flash("Invalid snack details provided.", "danger")
            return redirect(url_for("manage_snacks"))

        db.put_snack(
            {
                "snack_id": snack_id,
                "snack_name": snack_name,
                "category": category,
                "price": price,
                "description": description or existing.get("description", ""),
                "image_url": image_url,
                "available": available,
            }
        )
        flash(f"Updated snack '{snack_name}'.", "success")
        return redirect(url_for("manage_snacks"))

    @app.route("/admin/snacks/<snack_id>/toggle", methods=["POST"])
    @admin_required
    def toggle_snack(snack_id: str):
        existing = db.get_snack(snack_id)
        if not existing:
            abort(404)
        updated = {**existing, "available": not bool(existing.get("available", True))}
        db.put_snack(updated)
        state_label = "Available" if updated["available"] else "Out of Stock"
        flash(f"'{existing['snack_name']}' marked as {state_label}.", "info")
        return redirect(url_for("manage_snacks"))

    @app.route("/admin/snacks/<snack_id>/delete", methods=["POST"])
    @admin_required
    def delete_snack(snack_id: str):
        if not db.get_snack(snack_id):
            abort(404)
        db.delete_snack(snack_id)
        flash("Snack removed from menu.", "info")
        return redirect(url_for("manage_snacks"))

    # ==================== ERROR HANDLERS ====================

    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc):
        return (
            render_template(
                "error.html",
                code=400,
                title="Security Token Expired",
                message="Your form session expired or CSRF validation failed. Please refresh and try again.",
            ),
            400,
        )

    @app.errorhandler(403)
    def handle_403(exc):
        return (
            render_template(
                "error.html",
                code=403,
                title="Access Denied",
                message="You do not have permission to view this resource.",
            ),
            403,
        )

    @app.errorhandler(404)
    def handle_404(exc):
        return (
            render_template(
                "error.html",
                code=404,
                title="Scene Not Found",
                message="The page or movie resource you requested could not be found.",
            ),
            404,
        )

    @app.errorhandler(500)
    def handle_500(exc):
        logger.exception("Unhandled server error: %s", exc)
        return (
            render_template(
                "error.html",
                code=500,
                title="Projector Hiccup",
                message="An unexpected server error occurred. Please try again in a moment.",
            ),
            500,
        )

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=Config.DEBUG,
        use_reloader=Config.DEBUG and not is_demo_mode(),
    )
