
import os
import re
import time
import threading
import requests

from difflib import SequenceMatcher
from flask import Flask, render_template, jsonify, request
from dotenv import load_dotenv

# -----------------------------------------
# 1. INITIALIZATION
# -----------------------------------------

# Always load the .env file from this app.py folder.
# override=True makes the value in .env take priority over
# an older FUEL_API_KEY environment variable in the terminal.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")
load_dotenv(dotenv_path=ENV_PATH, override=True)

app = Flask(__name__)

BASE_URL = "https://fuel.indianapi.in"
LOCATION_URL = "https://lgd-json-api.vercel.app/api/search"

# Simple in-memory cache to reduce unnecessary API calls.
# Successful responses only are cached.
API_CACHE = {}
CACHE_LOCK = threading.Lock()


def get_cached_data(cache_key, ttl_seconds, loader):
    """Return cached data if fresh; otherwise load and cache it."""

    now = time.time()

    with CACHE_LOCK:
        cached = API_CACHE.get(cache_key)
        if cached and cached["expires_at"] > now:
            return cached["data"]

    data = loader()

    with CACHE_LOCK:
        API_CACHE[cache_key] = {
            "data": data,
            "expires_at": now + ttl_seconds
        }

    return data


# -----------------------------------------
# 2. FETCH FUEL API DATA
# -----------------------------------------

def fetch_api(endpoint, params=None):

    # Read the key at request time instead of keeping an old
    # key in a global HEADERS variable.
    api_key = os.getenv("FUEL_API_KEY", "").strip()

    if not api_key:
        raise ValueError(
            "FUEL_API_KEY is missing or empty in the .env file."
        )

    clean_params = params or {}
    cache_key = (
        "indian_api",
        endpoint,
        tuple(sorted(clean_params.items()))
    )

    # States and cities change infrequently. Fuel prices are
    # cached briefly so repeated page checks do not use requests.
    if endpoint in ("states", "cities"):
        cache_ttl = 60 * 60       # 1 hour
    elif endpoint == "live_fuel_price":
        cache_ttl = 10 * 60       # 10 minutes
    else:
        cache_ttl = 60            # 1 minute

    def make_request():
        response = requests.get(
            f"{BASE_URL}/{endpoint}",
            headers={
                "x-api-key": api_key,
                "accept": "application/json"
            },
            params=clean_params,
            timeout=20
        )

        # Do not automatically retry 429 responses. Repeated
        # retries can make a provider-side rate limit worse.
        response.raise_for_status()
        return response.json()

    return get_cached_data(cache_key, cache_ttl, make_request)


# -----------------------------------------
# 3. NORMALIZE LOCATION NAMES
# -----------------------------------------

def normalize_name(name):

    name = str(name or "").strip().lower()

    name = re.sub(r"[^a-z0-9\s]", "", name)

    name = re.sub(r"\s+", " ", name)

    return name


# -----------------------------------------
# 4. HANDLE CITY NAME ALIASES
# -----------------------------------------

def canonical_city(name):

    name = normalize_name(name)

    aliases = {
        "bengaluru": "bangalore",
        "bengaluru urban": "bangalore",
        "bengaluru rural": "bangalore rural"
    }

    return aliases.get(name, name)


# -----------------------------------------
# 5. FETCH LOCATIONS FROM LGD API
# -----------------------------------------

def search_lgd_locations(query):

    clean_query = str(query or "").strip().lower()
    cache_key = ("lgd_search", clean_query)

    def make_request():
        response = requests.get(
            LOCATION_URL,
            params={
                "q": query,
                "limit": 100
            },
            timeout=20
        )

        response.raise_for_status()
        result = response.json()
        return result.get("data", {})

    # LGD autocomplete results are cached for 6 hours.
    return get_cached_data(cache_key, 6 * 60 * 60, make_request)


# -----------------------------------------
# 6. CITY AUTOCOMPLETE API
# -----------------------------------------

@app.route("/api/location-suggestions")
def location_suggestions():

    query = request.args.get("query", "").strip()
    state = request.args.get("state", "").strip()

    if len(query) < 2 or not state:
        return jsonify([])

    try:

        data = search_lgd_locations(query)

        search_name = normalize_name(query)
        search_state = normalize_name(state)

        categories = [
            "districts",
            "subdistricts",
            "villages",
            "urban_local_bodies"
        ]

        suggestions = {}

        # SPECIAL BANGALORE HANDLING

        is_karnataka = search_state == "karnataka"

        if is_karnataka:

            bangalore_names = [
                "bangalore",
                "bengaluru",
                "bengaluru urban",
                "bengaluru north",
                "bengaluru south",
                "bengaluru east",
                "bengaluru west"
            ]

            if any(
                name.startswith(search_name)
                or search_name.startswith(name)
                for name in bangalore_names
            ):

                try:

                    fuel_cities = fetch_api("cities")

                    if isinstance(fuel_cities, list):

                        for item in fuel_cities:

                            city_name = (
                                item.get("city")
                                or item.get("name")
                                or ""
                            )

                            if normalize_name(city_name) in [
                                "bangalore",
                                "bangalore rural"
                            ]:

                                suggestions[
                                    normalize_name(city_name)
                                ] = {
                                    "name": city_name,
                                    "district": city_name
                                }

                except (requests.RequestException, ValueError) as e:

                    print("Bangalore City API Error:", e)

        # NORMAL LGD LOCATION SEARCH

        for category in categories:

            for item in data.get(category, []):

                name = item.get("name", "").strip()

                item_state = normalize_name(
                    item.get("stateName")
                )

                if item_state != search_state:
                    continue

                if not name:
                    continue

                if category == "districts":
                    district = name
                else:
                    district = item.get("districtName")

                if not district:
                    continue

                normalized = normalize_name(name)

                # Avoid Bengaluru sub-area suggestions

                if is_karnataka and (
                    normalized.startswith("bengaluru ")
                    or normalized == "bengaluru"
                ):
                    continue

                if normalized not in suggestions:

                    suggestions[normalized] = {
                        "name": name,
                        "district": district
                    }

        results = list(suggestions.values())

        results.sort(
            key=lambda item: (
                not normalize_name(
                    item["name"]
                ).startswith(search_name),
                item["name"]
            )
        )

        return jsonify(results[:15])

    except (requests.RequestException, ValueError) as e:

        print("Location Suggestion Error:", repr(e))

        return jsonify({
            "error": "Unable to load location suggestions"
        }), 502


# -----------------------------------------
# 7. FIND DISTRICT USING LGD API
# -----------------------------------------

def find_district(city, state):

    search_name = normalize_name(city)
    search_state = normalize_name(state)

    # SPECIAL BANGALORE MAPPING

    if search_state == "karnataka":

        if search_name in [
            "bangalore",
            "bengaluru",
            "bengaluru urban"
        ]:

            return {
                "district": "Bangalore",
                "state": state
            }

        if search_name in [
            "bangalore rural",
            "bengaluru rural"
        ]:

            return {
                "district": "Bangalore Rural",
                "state": state
            }

    # SEARCH LGD API

    data = search_lgd_locations(city)

    categories = [
        "districts",
        "subdistricts",
        "villages",
        "urban_local_bodies"
    ]

    candidates = []

    for category in categories:

        for item in data.get(category, []):

            name = normalize_name(item.get("name"))

            item_state = normalize_name(
                item.get("stateName")
            )

            if not name or item_state != search_state:
                continue

            if category == "districts":
                district = item.get("name")
            else:
                district = item.get("districtName")

            if not district:
                continue

            score = SequenceMatcher(
                None,
                search_name,
                name
            ).ratio()

            candidates.append({

                "name": item.get("name"),

                "district": district,

                "state": item.get("stateName"),

                "score": score

            })

    if not candidates:
        return None

    # EXACT MATCH

    exact_matches = [
        item for item in candidates
        if normalize_name(item["name"]) == search_name
    ]

    if exact_matches:

        return {
            "district": exact_matches[0]["district"],
            "state": exact_matches[0]["state"]
        }

    # SIMILAR SPELLING MATCH

    candidates.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    best_match = candidates[0]

    if best_match["score"] < 0.90:
        return None

    if (
        len(candidates) > 1
        and best_match["score"] - candidates[1]["score"] < 0.04
    ):
        return None

    return {
        "district": best_match["district"],
        "state": best_match["state"]
    }


# -----------------------------------------
# 8. HOME PAGE
# -----------------------------------------

@app.route("/")
def home():

    return render_template("index.html")


# -----------------------------------------
# 9. GET ALL STATES
# -----------------------------------------

@app.route("/api/states")
def get_states():

    try:

        data = fetch_api("states")

        print("STATES API RESPONSE:", data)

        return jsonify(data)

    except requests.RequestException as e:

        print("STATE API ERROR:", repr(e))

        if e.response is not None:

            print("STATUS CODE:", e.response.status_code)
            print("API RESPONSE:", e.response.text)

            if e.response.status_code == 429:
                return jsonify({
                    "error": "Indian API rate limit exceeded",
                    "status_code": 429,
                    "details": e.response.text[:1000],
                    "message": (
                        "The Indian API server is currently limiting requests. "
                        "This can be a per-key or provider/IP limit. Check the "
                        "Indian API dashboard and try again after the limit resets."
                    )
                }), 429

            return jsonify({
                "error": "Indian API request failed",
                "status_code": e.response.status_code,
                "details": e.response.text[:1000]
            }), 502

        return jsonify({
            "error": "Unable to connect to Indian API",
            "details": str(e)
        }), 502

    except ValueError as e:

        print("STATE CONFIGURATION ERROR:", e)

        return jsonify({
            "error": str(e)
        }), 500


# -----------------------------------------
# 10. GET ALL FUEL API CITIES
# -----------------------------------------

@app.route("/api/cities")
def get_cities():

    try:

        data = fetch_api("cities")

        return jsonify(data)

    except requests.RequestException as e:

        print("CITY API ERROR:", repr(e))

        status_code = e.response.status_code if e.response is not None else None

        return jsonify({
            "error": (
                "Indian API rate limit exceeded"
                if status_code == 429
                else "Unable to load cities"
            ),
            "status_code": status_code,
            "details": (
                e.response.text[:1000]
                if e.response is not None
                else str(e)
            )
        }), 429 if status_code == 429 else 502

    except ValueError as e:

        return jsonify({
            "error": str(e)
        }), 500


# -----------------------------------------
# 11. GET PETROL AND DIESEL PRICES
# -----------------------------------------

@app.route("/api/price")
def get_price():

    city = request.args.get(
        "city", ""
    ).strip()

    state = request.args.get(
        "state", ""
    ).strip()

    if not city or not state:

        return jsonify({
            "error": "Please enter a city and select a state."
        }), 400

    try:

        # STEP 1: IDENTIFY DISTRICT

        location = find_district(city, state)

        if not location:

            return jsonify({
                "error": (
                    "Unable to identify this city or its district. "
                    "Please check the spelling and state."
                )
            }), 404

        district = location["district"]

        # STEP 2: FETCH PETROL PRICES

        petrol_data = fetch_api(
            "live_fuel_price",
            {
                "fuel_type": "petrol",
                "location_type": "city"
            }
        )

        # STEP 3: FETCH DIESEL PRICES

        diesel_data = fetch_api(
            "live_fuel_price",
            {
                "fuel_type": "diesel",
                "location_type": "city"
            }
        )

        # STEP 4: MATCH CITY AND DISTRICT

        def find_price(data):

            if not isinstance(data, list):
                return None

            search_names = {
                canonical_city(city),
                canonical_city(district)
            }

            for item in data:

                api_city = canonical_city(
                    item.get("city")
                )

                if api_city in search_names:
                    return item

            return None

        petrol = find_price(petrol_data)
        diesel = find_price(diesel_data)

        # STEP 5: RETURN RESULTS

        return jsonify({

            "city": city,

            "district": district,

            "state": location["state"],

            "petrol": petrol,

            "diesel": diesel

        })

    except requests.RequestException as e:

        print("PRICE API CONNECTION ERROR:", repr(e))

        if e.response is not None:
            print("STATUS CODE:", e.response.status_code)
            print("API RESPONSE:", e.response.text)

        return jsonify({
            "error": "Unable to connect to the location or fuel price service.",
            "details": str(e)
        }), 502

    except ValueError as e:

        print("PRICE CONFIGURATION ERROR:", e)

        return jsonify({
            "error": str(e)
        }), 500


# -----------------------------------------
# 12. RUN FLASK APPLICATION
# -----------------------------------------

if __name__ == "__main__":

    loaded_key = os.getenv("FUEL_API_KEY", "").strip()

    print("\\n-----------------------------------------")
    print("FUEL PRICE TRACKER INDIA")
    print("ENV FILE:", ENV_PATH)
    print("API KEY LOADED:", "YES" if loaded_key else "NO")
    print(
        "API KEY ENDING:",
        loaded_key[-4:] if loaded_key else "MISSING"
    )
    print("-----------------------------------------\\n")

    app.run(debug=True)
