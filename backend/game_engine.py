import json
import random
import re
import time
import urllib.parse
import urllib.request

import sql

START_ICAO = "EFHK"
START_FUEL = 3
TRAVEL_COSTS = {"icao": 3, "random": 1}
ICAO_PATTERN = re.compile(r"^[A-Z0-9]{3,10}$")

ITEMS = {
    "fuel": {"type": "fuel", "name": "Polttoaine", "icon": "fuel",
             "description": "Aine, jonka avulla pystyy matkustamaan lentoasemilla. Kuluu lentoasemaa vaihtaessa."},
    "key": {"type": "key", "name": "Avain", "icon": "key",
            "description": "Yleisavain... ehkä tätä on mahdollista käyttää johonkin?"},
    "trash": {"type": "trash", "name": "Roska", "icon": "question",
              "description": "Ei mitään käyttöä.. Miksi ikinä ottaisit tämän...?"},
}

NOTE_DESCRIPTIONS = [
    "Selviytyjät!!! Kokoonnutaan kaikki lentokentällä {fill}...",
    "Kaikki j#lj##lä ole... ihmiset! Tulkaa kentälle {fill}...",
    "Suunta... {fill}, pysykää elossa!",
    "Radiosta kuului koodi {fill}, menossa sinne! T: I...",
    "KAIKKI KUOLEE!!! PELASTUSTA EI LÖYDY... PAITSI? KENTÄLLÄ {fill}",
]

NOTE_LOCATIONS = ["Kahvila", "Ravintola", "Info-huone", "Odotusaula"]
RANDOM_LOCATIONS = ["Apteekki", "Matkatavaranouto", "Turvatarkastus"]

NOTE_TEXTS = [
    "Päätit tutkia paikkaa {place}, josta löytyi seinässä oleva lappu.",
    "Aloitit kävelyn paikkaa {place} kohti, mutta huomasit maassa olevan lapun.",
    "Yritit päästä paikkaan {place}, mutta eksyit... Matkalla kuitenkin löytyi erikoinen lappu.",
    "Paikan {place} tutkinnan jälkeen sait yhden lapun.",
]
FILLER_TEXTS = [
    "Kuljit paikan {place} läpi, mutta et löydä mitään hyödyllistä.",
    "Tutkit paikkaa {place} huolellisesti... Pelkkää roskaa ja pölyä.",
    "Huomasit liikkuvan asian paikalla {place}, mutta se ehti juosta pois...",
    "Paikalla {place} löydät vanhoja jalanjälkiä. Ne eivät johda minnekään.",
]
ITEM_GAIN_TEXTS = [
    "Kuljit paikan {place} läpi ja löysit {item}!",
    "Huomaat liikkuvan koiran paikalla {place}. Jahtaamisen jälkeen revit sen hampaista {item}!",
    "Tutkit paikkaa {place}... Lattia romahtaa altasi! Lattian alla oli {item}.",
]
FUEL_LOSS_TEXTS = [
    "Iso raivotautinen koira alkaa juosta sinua päin!!! Heität polttoainekanisterin sitä päin.",
    "Paikalla {place} alkaa olla tosi kylmä... Käytät polttoaineen nuotion tekemiseen.",
    "Tutkit aluetta {place}... Sinulle tulee niin tylsä olo, että heität polttoaineen pois!",
]
RANDOM_EVENT_WEIGHTS = [(50, "filler"), (30, "item_gain"), (10, "door"), (10, "fuel_loss")]

WEATHER_CODES = {
    0: "Selkeää", 1: "Enimmäkseen selkeää", 2: "Puolipilvistä", 3: "Pilvistä",
    45: "Sumua", 48: "Huurtavaa sumua", 51: "Tihkusadetta", 53: "Tihkusadetta",
    55: "Tihkusadetta", 61: "Sadetta", 63: "Sadetta", 65: "Kovaa sadetta",
    71: "Lumisadetta", 73: "Lumisadetta", 75: "Kovaa lumisadetta",
    80: "Sadekuuroja", 81: "Sadekuuroja", 82: "Voimakkaita sadekuuroja",
    95: "Ukkosta", 96: "Ukkosta ja rakeita", 99: "Ukkosta ja rakeita",
}
_weather_cache = {}


class GameError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def choose_outcome(outcomes):
    """outcomes: [(prosentti, tulos), ...], prosenttien summa on 100."""
    if sum(chance for chance, _ in outcomes) != 100:
        raise ValueError("Tulosten prosenttiosuuksien summan pitää olla 100.")
    roll = random.random() * 100
    total = 0
    for chance, outcome in outcomes:
        total += chance
        if roll <= total:
            return outcome
    return outcomes[-1][1]


def get_airport(icao):
    row = sql.sql_fetchone(
        "SELECT ident, name, municipality, iso_country, latitude_deg, longitude_deg "
        "FROM airport WHERE ident = %s", (icao,))
    if not row:
        return None
    return {"icao": row[0], "name": row[1], "municipality": row[2],
            "country": row[3], "lat": row[4], "lon": row[5]}


def get_random_icao(exclude=""):
    row = sql.sql_fetchone(
        "SELECT ident FROM airport WHERE char_length(ident) = 4 AND ident <> %s "
        "ORDER BY rand() LIMIT 1", (exclude,))
    return row[0]


def fetch_weather(airport):
    """Hakee sään Open-Meteo-rajapinnasta (ulkoinen tietolähde). Palauttaa None jos haku epäonnistuu."""
    if not airport or airport["lat"] is None or airport["lon"] is None:
        return None
    cached = _weather_cache.get(airport["icao"])
    if cached and time.time() - cached[0] < 600:
        return cached[1]

    query = urllib.parse.urlencode({
        "latitude": airport["lat"], "longitude": airport["lon"],
        "current": "temperature_2m,weather_code,wind_speed_10m",
    })
    try:
        with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + query, timeout=4) as response:
            current = json.load(response)["current"]
        weather = {
            "temperature": current["temperature_2m"],
            "wind": current["wind_speed_10m"],
            "description": WEATHER_CODES.get(current["weather_code"], "Tuntematon sää"),
        }
    except (OSError, ValueError, KeyError):
        return None
    _weather_cache[airport["icao"]] = (time.time(), weather)
    return weather


class Game:

    def __init__(self, game_id, account_id, location, target_icao):
        self.game_id = game_id
        self.account_id = account_id
        self.icao = location
        self.target_icao = target_icao
        self.inventory = self._load_inventory()
        self.areas = self._load_areas(self.icao) or self._roll_areas(self.icao)

    @classmethod
    def load(cls, account_id, game_id):
        row = sql.sql_fetchone(
            "SELECT location, wincon FROM game WHERE id = %s AND account_id = %s",
            (game_id, account_id))
        if row is None:
            raise GameError("Tallennusta ei löytynyt.", 404)
        location = (row[0] or START_ICAO).upper()
        target = row[1].upper() if row[1] else None
        if not target:
            target = get_random_icao(location)
            sql.sql_execute("UPDATE game SET wincon = %s WHERE id = %s", (target, game_id))
        sql.sql_execute("UPDATE game SET last_played = NOW() WHERE id = %s", (game_id,))
        return cls(game_id, account_id, location, target)

    # --- tavarat ---

    def _load_inventory(self):
        rows = sql.sql_result(
            "SELECT item_key, item_type, item_name, item_description, icon, quantity "
            "FROM inventory WHERE game_id = %s", (self.game_id,)) or []
        inventory = {}
        for key, item_type, name, description, icon, quantity in rows:
            inventory[key] = {"key": key, "type": item_type, "name": name,
                              "description": description, "icon": icon, "quantity": int(quantity)}
        if "fuel" not in inventory:
            inventory["fuel"] = dict(ITEMS["fuel"], key="fuel", quantity=0)
            self.inventory = inventory
            self.add_item(inventory["fuel"], START_FUEL)
        return inventory

    def count(self, key):
        item = self.inventory.get(key)
        return item["quantity"] if item else 0

    def add_item(self, item, amount=1):
        key = item["key"]
        if key not in self.inventory:
            self.inventory[key] = dict(item, quantity=0)
        self.inventory[key]["quantity"] += amount
        self._save_item(self.inventory[key])

    def remove_item(self, key, amount=1):
        item = self.inventory.get(key)
        if item is None:
            return
        item["quantity"] = max(0, item["quantity"] - amount)
        if item["quantity"] == 0 and key != "fuel":
            del self.inventory[key]
            sql.sql_execute("DELETE FROM inventory WHERE game_id = %s AND item_key = %s",
                            (self.game_id, key))
        else:
            self._save_item(item)

    def _save_item(self, item):
        sql.sql_execute(
            "INSERT INTO inventory "
            "(game_id, item_type, item_key, item_name, item_description, icon, quantity) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE quantity = VALUES(quantity)",
            (self.game_id, item["type"], item["key"], item["name"],
             item["description"], item["icon"], item["quantity"]))

    # --- vihjelaput: sama pelaaja, sama tallennus -> samat laput ---

    def _all_notes(self):
        rng = random.Random(f"{self.game_id}-notes")
        descriptions = list(NOTE_DESCRIPTIONS)
        notes = []
        for i, char in enumerate(self.target_icao):
            text = rng.choice(descriptions)
            descriptions.remove(text)
            fill = "****"[:i] + char + "****"[i + 1:]
            notes.append({"key": f"note_{i}", "type": "note", "name": f"Vihjelappu {i + 1}",
                          "description": text.format(fill=fill),
                          "icon": rng.choice(["note", "torn_note"])})
        rng.shuffle(notes)
        return notes

    def next_note(self):
        for note in self._all_notes():
            if note["key"] not in self.inventory:
                return note
        return None

    # --- alueet ---

    def _load_areas(self, icao):
        rows = sql.sql_result(
            "SELECT location_name, event_type, finished FROM visited_locations "
            "WHERE game_id = %s AND icao = %s ORDER BY location_name", (self.game_id, icao)) or []
        return [{"name": n, "type": t, "finished": bool(f)} for n, t, f in rows]

    def _roll_areas(self, icao):
        rng = random.Random(f"{self.game_id}{icao}")
        possible = NOTE_LOCATIONS + RANDOM_LOCATIONS
        areas = []
        if self.next_note():
            name = rng.choice(NOTE_LOCATIONS)
            possible.remove(name)
            areas.append({"name": name, "type": "note", "finished": False})
        for _ in range(rng.randrange(2, 4)):
            name = rng.choice(possible)
            possible.remove(name)
            areas.append({"name": name, "type": "event", "finished": False})
        areas.sort(key=lambda area: area["name"])
        for area in areas:
            sql.sql_execute(
                "INSERT INTO visited_locations (game_id, icao, location_name, event_type, finished) "
                "VALUES (%s, %s, %s, %s, 0)", (self.game_id, icao, area["name"], area["type"]))
        return areas

    def find_area(self, name):
        for area in self.areas:
            if area["name"] == name:
                return area
        raise GameError("Aluetta ei löytynyt.", 404)

    # --- tapahtumat ---

    def start_event(self, name, pending):
        area = self.find_area(name)
        if pending and pending.get("game_id") == self.game_id and pending.get("icao") == self.icao \
                and pending.get("area") == name:
            return pending
        if area["finished"]:
            raise GameError("Tämä alue on jo tutkittu.")

        if area["type"] == "note" and self.next_note():
            kind = "note"
        elif area["type"] == "note":
            kind = "filler"
        else:
            kind = choose_outcome(RANDOM_EVENT_WEIGHTS)

        scene = {"game_id": self.game_id, "icao": self.icao, "area": name, "kind": kind,
                 "text": "", "choices": ["Jatka"], "data": {}}
        if kind == "note":
            scene["text"] = random.choice(NOTE_TEXTS).format(place=name)
            scene["choices"] = ["Ota mukaan"]
        elif kind == "filler":
            scene["text"] = random.choice(FILLER_TEXTS).format(place=name)
        elif kind == "item_gain":
            key = random.choice(["fuel", "key", "trash"])
            item = ITEMS[key]
            amount = choose_outcome([(55, 1), (25, 2), (15, 3), (5, 4)])
            label = f"{item['name']} x{amount}" if amount > 1 else item["name"]
            scene["text"] = random.choice(ITEM_GAIN_TEXTS).format(place=name, item=label)
            scene["data"] = {"item": key, "amount": amount}
        elif kind == "fuel_loss":
            scene["text"] = random.choice(FUEL_LOSS_TEXTS).format(place=name)
        else:
            options = [("walk", "Kävele ohi")]
            if self.count("fuel") > 0:
                options.append(("fuel", "Sytytä tuleen (käyttää polttoainetta)"))
            if self.count("key") > 0:
                options.append(("key", "Käytä avainta"))
            scene["text"] = f"Paikan {name} lähellä olevassa seinässä huomaat lukitun oven."
            scene["choices"] = [label for _, label in options]
            scene["data"] = {"options": [code for code, _ in options]}

        area["finished"] = True
        sql.sql_execute(
            "UPDATE visited_locations SET finished = 1 "
            "WHERE game_id = %s AND icao = %s AND location_name = %s",
            (self.game_id, self.icao, name))
        return scene

    def resolve_event(self, pending, choice):
        if not pending or pending.get("game_id") != self.game_id or pending.get("icao") != self.icao:
            raise GameError("Ei käynnissä olevaa tapahtumaa.")
        if not isinstance(choice, int) or not 0 <= choice < len(pending["choices"]):
            raise GameError("Virheellinen valinta.")
        message = self._apply_event(pending, choice)
        sql.sql_execute("UPDATE game SET last_played = NOW() WHERE id = %s", (self.game_id,))
        return message

    def _apply_event(self, pending, choice):
        kind = pending["kind"]
        data = pending["data"]
        if kind == "note":
            note = self.next_note()
            if note is None:
                return "Lappu oli jo kadonnut tuuleen."
            self.add_item(note)
            return "Otit lapun mukaan... Voit lukea sitä tavaraluettelosta."
        if kind == "item_gain":
            item = dict(ITEMS[data["item"]], key=data["item"])
            self.add_item(item, data["amount"])
            return f"Sait: {item['name']} x{data['amount']}"
        if kind == "fuel_loss":
            if self.count("fuel") > 0:
                self.remove_item("fuel")
                return "Menetit yhden polttoaineen."
            return "Onneksi sinulla ei ollut polttoainetta menetettäväksi."
        if kind == "door":
            return self._open_door(data["options"][choice])
        return "Mitään ei tapahtunut."

    def _open_door(self, code):
        if code == "walk":
            return "Kävelit oven ohi."
        if code == "fuel":
            if self.count("fuel") < 1:
                raise GameError("Polttoaine ei riitä.")
            self.remove_item("fuel")
            outcome = choose_outcome([(15, "huge_win"), (25, "win"), (60, "loss")])
        else:
            if self.count("key") < 1:
                raise GameError("Sinulla ei ole avainta.")
            self.remove_item("key")
            outcome = choose_outcome([(15, "max_win"), (35, "huge_win"), (35, "win"), (15, "loss")])

        if outcome == "max_win":
            self.add_item({
                "key": "answer_note", "type": "note", "name": "Vastauslappu", "icon": "note",
                "description": "Hahaha! Kukaan ei tiedä, että kaikki ihmiset meni piiloon "
                               f"lentoasemalle '{self.target_icao}'"})
            return "Oven takana löytyi vastauslappu!?!? Lue se heti tavaraluettelosta!"
        if outcome == "huge_win":
            self.add_item(dict(ITEMS["fuel"], key="fuel"), 3)
            return "Oven takana oli hylätty varasto, jossa oli monta polttoainekanisteria! Sait 3 polttoainetta."
        if outcome == "win":
            self.add_item(dict(ITEMS["fuel"], key="fuel"), 1)
            return "Ovi johtaa varastoon, josta löytyi yksi polttoainekanisteri."
        return "Oven takana oli lappu... jossa lukee että käytit ajan hukkaan!"

    # --- matkustus ---

    def travel(self, mode, icao=None):
        cost = TRAVEL_COSTS.get(mode)
        if cost is None:
            raise GameError("Tuntematon matkustustapa.")
        fuel = self.count("fuel")
        if fuel < cost:
            raise GameError(f"Polttoaine ei riitä! (Puuttuu {cost - fuel})")

        if mode == "icao":
            icao = str(icao or "").strip().upper()
            if not ICAO_PATTERN.match(icao) or get_airport(icao) is None:
                raise GameError("ICAO-koodi ei toiminut.")
            if icao == self.icao:
                raise GameError("Olet jo tällä lentoasemalla.")
        else:
            icao = get_random_icao(self.icao)

        self.remove_item("fuel", cost)
        self.icao = icao
        sql.sql_execute("UPDATE game SET location = %s, last_played = NOW() WHERE id = %s",
                        (icao, self.game_id))
        self.areas = self._load_areas(icao) or self._roll_areas(icao)

    # --- loppu ---

    def save(self):
        sql.sql_execute("UPDATE game SET location = %s, last_played = NOW() WHERE id = %s",
                        (self.icao, self.game_id))

    def check_end(self):
        """Päättää pelin tarvittaessa ja palauttaa lopputuloksen, muuten None."""
        if self.icao == self.target_icao:
            return self._finish(True, "Voitit! Löysit oikealle lentoasemalle.")
        nothing_left = all(area["finished"] for area in self.areas)
        if self.count("fuel") == 0 and nothing_left:
            return self._finish(False, "Hävisit! Polttoaine loppui eikä lentoasemalla ole enää tutkittavaa.")
        return None

    def _finish(self, won, message):
        column = "win" if won else "loss"
        sql.sql_execute(f"UPDATE account SET `{column}` = `{column}` + 1 WHERE id = %s", (self.account_id,))
        sql.sql_execute("DELETE FROM game WHERE id = %s AND account_id = %s", (self.game_id, self.account_id))
        target = get_airport(self.target_icao)
        return {"won": won, "message": message, "target": self.target_icao,
                "targetName": target["name"] if target else self.target_icao}

    def state(self):
        airport = get_airport(self.icao) or {
            "icao": self.icao, "name": self.icao, "municipality": None,
            "country": None, "lat": None, "lon": None}
        return {
            "airport": airport,
            "fuel": self.count("fuel"),
            "inventory": [i for i in self.inventory.values() if i["quantity"] > 0 or i["key"] == "fuel"],
            "areas": [{"name": a["name"], "finished": a["finished"]} for a in self.areas],
            "costs": TRAVEL_COSTS,
        }
