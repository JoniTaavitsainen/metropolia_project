"use strict";

const API_URL = window.location.port === "5000" ? "" : "http://localhost:5000";


const authView = document.getElementById("auth-view");
const savesView = document.getElementById("saves-view");
const gameView = document.getElementById("game-view");

const form = document.getElementById("auth-form");
const username = document.getElementById("username");
const password = document.getElementById("password");
const confirmPassword = document.getElementById("confirm-password");
const confirmContainer = document.getElementById("confirm-container");
const submitBtn = document.getElementById("submit-btn");
const loginTab = document.getElementById("tab-login");
const registerTab = document.getElementById("tab-register");
const message = document.getElementById("message");


const currentUser = document.getElementById("current-user");
const logoutBtn = document.getElementById("logout-btn");
const record = document.getElementById("record");
const saveList = document.getElementById("save-list");
const noSaves = document.getElementById("no-saves");
const newSaveBtn = document.getElementById("new-save-btn");
const savesMessage = document.getElementById("saves-message");

let registerMode = false;



async function api(path, method = "GET", body = null) {
    const options = {
        method: method,
        credentials: "include" // lähettää ja vastaanottaa istuntoevästeen
    };
    if (body !== null) {
        options.headers = { "Content-Type": "application/json" };
        options.body = JSON.stringify(body);
    }
    const response = await fetch(API_URL + path, options);
    return response.json();
}

function showView(view) {
    authView.hidden = view !== "auth";
    savesView.hidden = view !== "saves";
    gameView.hidden = view !== "game";
}

function showMessage(text, success) {
    message.textContent = text;
    message.className = success ? "ok" : "error";
}

function showSavesMessage(text, success) {
    savesMessage.textContent = text;
    savesMessage.className = success ? "ok" : "error";
}

function formatDate(text) {
    // palvelin antaa muodon "2026-11-25 12:30:00"
    const date = new Date(String(text).replace(" ", "T"));
    return isNaN(date) ? String(text) : date.toLocaleString("fi-FI");
}



// login ja käyttäjätunnuksen luonti vaihto

function setLoginMode() {
    registerMode = false;

    confirmContainer.hidden = true;
    confirmPassword.required = false;

    registerTab.hidden = false; // "Luo uusi käyttäjä" näkyy
    loginTab.hidden = true;

    submitBtn.textContent = "Kirjaudu sisään";

    message.textContent = "";
}

function setRegisterMode() {
    registerMode = true;

    confirmContainer.hidden = false;
    confirmPassword.required = true;

    registerTab.hidden = true;
    loginTab.hidden = false; // "Kirjaudu sisään" -nappi takaisin

    submitBtn.textContent = "Luo uusi käyttäjä";

    message.textContent = "";
}

loginTab.onclick = setLoginMode;
registerTab.onclick = setRegisterMode;

form.addEventListener("submit", async function (event) {

    event.preventDefault();

    const name = username.value.trim();
    const pass = password.value;

    // tarkistaa salasanan
    if (registerMode && pass !== confirmPassword.value) {
        showMessage("Salasanat eivät täsmää!", false);
        return;
    }

    submitBtn.disabled = true;

    try {
        const result = await api(
            registerMode ? "/api/register" : "/api/login",
            "POST",
            { username: name, password: pass }
        );

        if (!result.success) {
            showMessage(result.message, false);
        } else if (registerMode) {
            // käyttäjä luotu -> takaisin kirjautumiseen, nimi jää kenttään
            password.value = "";
            confirmPassword.value = "";
            setLoginMode();
            showMessage(result.message + " Kirjaudu nyt sisään.", true);
        } else {
            // resetoi lomakekentät kirjautumisen jälkeen
            form.reset();
            message.textContent = "";
            await openSaves(result.username);
        }
    } catch (error) {
        showMessage("Palvelimeen ei saatu yhteyttä.", false);
    } finally {
        submitBtn.disabled = false;
    }
});




async function openSaves(name) {
    currentUser.textContent = name;
    savesMessage.textContent = "";
    showView("saves");
    await loadSaves();
}

async function loadSaves() {
    try {
        const result = await api("/api/saves");

        if (!result.success) {
            // istunto vanhentunut -> takaisin kirjautumiseen
            showView("auth");
            showMessage(result.message, false);
            return;
        }

        record.textContent = "voittoja: " + result.wins + "  häviöitä: " + result.losses;
        renderSaves(result.saves);
    } catch (error) {
        showSavesMessage("Tallennuksia ei saatu ladattua.", false);
    }
}

function renderSaves(saves) {
    saveList.replaceChildren();
    noSaves.hidden = saves.length > 0;

    saves.forEach(function (save) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "save-item";

        const title = document.createElement("span");
        title.className = "title";
        title.textContent = "Tallennus " + save.slot;

        const meta = document.createElement("span");
        meta.className = "meta";
        meta.textContent = "Viimeksi pelattu: " + formatDate(save.lastPlayed);

        button.append(title, meta);
        button.onclick = function () {
            selectSave(save.id);
        };

        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "delete-save";
        deleteButton.textContent = "Poista";
        deleteButton.setAttribute("aria-label", "Poista tallennus " + save.slot);
        deleteButton.onclick = async function () {
            if (!window.confirm("Haluatko poistaa tallennuksen " + save.slot + "?")) {
                return;
            }
            deleteButton.disabled = true;
            try {
                const result = await api("/api/saves/" + save.id + "/delete", "POST");
                if (!result.success) {
                    showSavesMessage(result.message, false);
                    return;
                }
                savesMessage.textContent = "";
                await loadSaves();
            } catch (error) {
                showSavesMessage("Tallennusta ei saatu poistettua.", false);
            } finally {
                deleteButton.disabled = false;
            }
        };

        item.append(button, deleteButton);
        saveList.append(item);
    });
}
function selectSave(id) {
    sessionStorage.setItem("selectedSaveId", String(id));
    startGame(id);
}

newSaveBtn.onclick = async function () {
    newSaveBtn.disabled = true;
    try {
        const result = await api("/api/saves", "POST");
        if (result.success) {
            savesMessage.textContent = "";
            await loadSaves();
        } else {
            showSavesMessage(result.message, false);
        }
    } catch (error) {
        showSavesMessage("Palvelimeen ei saatu yhteyttä.", false);
    } finally {
        newSaveBtn.disabled = false;
    }
};

logoutBtn.onclick = async function () {
    try {
        await api("/api/logout", "POST");
    } catch (error) {
        // vaikka yhteys katkeaisi, palataan kirjautumiseen
    }
    sessionStorage.removeItem("selectedSaveId");
    setLoginMode();
    showView("auth");
};




// ---------- peli ----------

const IMAGE_EXTENSIONS = ["jpg", "png", "webp"];

const sceneBox = document.getElementById("scene");
const airportName = document.getElementById("airport-name");
const airportInfo = document.getElementById("airport-info");
const fuelInfo = document.getElementById("fuel-info");
const weatherInfo = document.getElementById("weather-info");
const speakerBox = document.getElementById("speaker");
const dialogueText = document.getElementById("dialogue-text");
const optionList = document.getElementById("options");
const icaoForm = document.getElementById("icao-form");
const icaoInput = document.getElementById("icao-input");
const inventoryModal = document.getElementById("inventory-modal");
const inventoryList = document.getElementById("inventory-list");

let current = null;
let currentOptions = [];
let backgroundRequest = 0;
let leafletMap = null;
let mapMarker = null;


function imageUrls(folder, name) {
    return IMAGE_EXTENSIONS.map(function (ext) {
        return "images/" + folder + "/" + name + "." + ext;
    });
}

function imageExists(url) {
    return new Promise(function (resolve) {
        const img = new Image();
        img.onload = function () { resolve(true); };
        img.onerror = function () { resolve(false); };
        img.src = url;
    });
}

async function setBackground(urls) {
    const request = ++backgroundRequest;
    const candidates = urls.includes("images/main.png") ? urls : urls.concat("images/main.png");
    for (const url of candidates) {
        const found = await imageExists(url);
        if (request !== backgroundRequest) {
            return;
        }
        if (found) {
            sceneBox.style.backgroundImage = 'url("' + url + '")';
            return;
        }
    }
    if (request === backgroundRequest) {
        sceneBox.style.backgroundImage = "none";
    }
}

function showAirportBackground() {
    setBackground(["images/main.png"]);
}

function showAreaBackground(area) {
    setBackground(["images/" + encodeURIComponent(area.toLowerCase()) + ".png"]);
}


function say(text, options, speaker) {
    speakerBox.textContent = speaker || "";
    speakerBox.hidden = !speaker;
    dialogueText.textContent = text;
    icaoForm.hidden = true;
    currentOptions = options;

    optionList.replaceChildren();
    options.forEach(function (option) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = option.label;
        button.disabled = Boolean(option.disabled);
        button.onclick = option.action;
        item.append(button);
        optionList.append(item);
    });
}

document.addEventListener("keydown", function (event) {
    const typing = event.target.closest("input");
    if (gameView.hidden || typing || !inventoryModal.hidden) {
        return;
    }
    const option = currentOptions[Number(event.key) - 1];
    if (option && !option.disabled) {
        option.action();
    }
});


function renderStatus() {
    const state = current.state;
    airportName.textContent = state.airport.name;
    airportInfo.textContent = state.airport.icao + (state.airport.municipality ? ", " + state.airport.municipality : "");
    fuelInfo.textContent = "Polttoaine: " + state.fuel;

    if (current.icao !== state.airport.icao) {
        current.icao = state.airport.icao;
        updateMap();
        loadWeather();
    }
}

function updateMap() {
    const airport = current.state.airport;
    if (typeof L === "undefined" || airport.lat === null || airport.lon === null) {
        return;
    }
    const position = [airport.lat, airport.lon];
    if (leafletMap === null) {
        leafletMap = L.map("map", { zoomControl: false, attributionControl: false });
        L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            { maxZoom: 17 }).addTo(leafletMap);
    }
    leafletMap.setView(position, 9);
    if (mapMarker !== null) {
        mapMarker.remove();
    }
    mapMarker = L.marker(position).addTo(leafletMap);
    leafletMap.invalidateSize();
}

async function loadWeather() {
    weatherInfo.textContent = "";
    const id = current.id;
    const icao = current.icao;
    try {
        const result = await api("/api/saves/" + id + "/weather");
        if (current === null || current.id !== id || current.icao !== icao || !result.weather) {
            return;
        }
        const w = result.weather;
        weatherInfo.textContent = w.description + ", " + w.temperature + " °C, tuuli " + w.wind + " km/h";
    } catch (error) {
        weatherInfo.textContent = "";
    }
}


// tavaraluettelo
function openInventory() {
    inventoryList.replaceChildren();
    current.state.inventory.forEach(function (item) {
        const li = document.createElement("li");
        const title = document.createElement("strong");
        title.textContent = item.name + (item.quantity > 1 ? " x" + item.quantity : "");
        const description = document.createElement("span");
        description.textContent = item.description;
        li.append(title, description);
        inventoryList.append(li);
    });
    inventoryModal.hidden = false;
}

document.getElementById("backpack-btn").onclick = function () {
    if (current !== null && current.state !== null) {
        openInventory();
    }
};
document.getElementById("inventory-close").onclick = function () {
    inventoryModal.hidden = true;
};


// ---------- pelin kulku ----------

async function startGame(id) {
    current = { id: id, state: null, icao: null };
    inventoryModal.hidden = true;
    backgroundRequest++;
    sceneBox.style.backgroundImage = "none";
    airportName.textContent = "";
    airportInfo.textContent = "";
    fuelInfo.textContent = "";
    weatherInfo.textContent = "";
    showView("game");
    say("Ladataan peliä...", []);

    try {
        const result = await api("/api/saves/" + id);
        handleResult(result, arrive);
    } catch (error) {
        await leaveGame();
        showSavesMessage("Palvelimeen ei saatu yhteyttä.", false);
    }
}

// Käsittelee palvelimen vastauksen: virhe, pelin loppu tai uusi tila.
function handleResult(result, next) {
    if (current === null) {
        return;
    }
    if (!result.success) {
        if (current.state === null) {
            leaveGame().then(function () { showSavesMessage(result.message, false); });
            return;
        }
        say(result.message, [{ label: "Takaisin", action: mainMenu }]);
        return;
    }
    if (result.ended) {
        showEnding(result.ended);
        return;
    }
    current.state = result.state;
    renderStatus();
    next();
}

async function request(path, body, next) {
    try {
        const result = await api(path, "POST", body);
        handleResult(result, next);
    } catch (error) {
        say("Palvelimeen ei saatu yhteyttä.", [{ label: "Takaisin", action: mainMenu }]);
    }
}

function arrive() {
    const airport = current.state.airport;
    showAirportBackground();
    const place = airport.municipality ? ", " + airport.municipality : "";
    say("Saavut lentoasemalle " + airport.name + " (" + airport.icao + ")" + place + ".",
        [{ label: "Jatka", action: mainMenu }]);
}

function mainMenu() {
    showAirportBackground();
    const state = current.state;
    say("Mitä haluat tehdä?", [
        { label: "Tutki nykyisen lentoaseman (" + state.airport.icao + ")", action: exploreMenu },
        { label: "Avaa tavaraluettelo", action: openInventory },
        { label: "Vaihda lentoasema", action: travelMenu },
        { label: "Tallenna ja sulje peli", action: saveAndQuit },
    ], state.airport.name);
}

async function saveAndQuit() {
    try {
        await api("/api/saves/" + current.id + "/save", "POST");
    } catch (error) {
        say("Tallennus epäonnistui.", [{ label: "Takaisin", action: mainMenu }]);
        return;
    }
    await leaveGame();
}

function exploreMenu() {
    showAirportBackground();
    const options = current.state.areas.map(function (area) {
        return {
            label: area.finished ? area.name + " (tutkittu)" : area.name,
            disabled: area.finished,
            action: function () { openArea(area.name); },
        };
    });
    options.push({ label: "Takaisin", action: mainMenu });
    say("Valitse alue, jonka haluat tutkia:", options, "Tutkinta alueet");
}

async function openArea(name) {
    try {
        const result = await api("/api/saves/" + current.id + "/event", "POST", { area: name });
        if (!result.success) {
            say(result.message, [{ label: "Takaisin", action: exploreMenu }]);
            return;
        }
        const scene = result.scene;
        showAreaBackground(scene.area);
        say(scene.text, scene.choices.map(function (label, index) {
            return { label: label, action: function () { chooseEventOption(index); } };
        }), scene.area);
    } catch (error) {
        say("Palvelimeen ei saatu yhteyttä.", [{ label: "Takaisin", action: exploreMenu }]);
    }
}

async function chooseEventOption(index) {
    try {
        const result = await api("/api/saves/" + current.id + "/event/choose", "POST", { choice: index });
        if (!result.success) {
            say(result.message, [{ label: "Takaisin", action: exploreMenu }]);
            return;
        }
        say(result.message, [{
            label: "Jatka",
            action: function () { handleResult(result, exploreMenu); },
        }]);
    } catch (error) {
        say("Palvelimeen ei saatu yhteyttä.", [{ label: "Takaisin", action: exploreMenu }]);
    }
}

function travelMenu() {
    const costs = current.state.costs;
    setBackground(["images/travel.png"]);
    say("Lentoaseman vaihto", [
        { label: "Vaihto ICAO-koodilla [Hinta: " + costs.icao + " polttoainetta]", action: askIcao },
        { label: "Vaihto satunnaiseen lentoasemaan [Hinta: " + costs.random + " polttoaine]",
          action: function () { travel("random", null); } },
        { label: "Takaisin", action: mainMenu },
    ]);
}

function askIcao() {
    say("Syötä ICAO-koodi:", [{ label: "Takaisin", action: travelMenu }]);
    icaoForm.hidden = false;
    icaoInput.value = "";
    icaoInput.focus();
}

icaoForm.addEventListener("submit", function (event) {
    event.preventDefault();
    travel("icao", icaoInput.value);
});

async function travel(mode, icao) {
    try {
        const result = await api("/api/saves/" + current.id + "/travel", "POST", { mode: mode, icao: icao });
        if (!result.success) {
            say(result.message, [{ label: "Takaisin", action: travelMenu }]);
            return;
        }
        handleResult(result, arrive);
    } catch (error) {
        say("Palvelimeen ei saatu yhteyttä.", [{ label: "Takaisin", action: travelMenu }]);
    }
}

function showEnding(ended) {
    setBackground(imageUrls("endings", ended.won ? "win" : "lose"));
    say(ended.message + "\nOikea lentoasema oli " + ended.targetName + " (" + ended.target + ").",
        [{ label: "Takaisin valikkoon", action: leaveGame }]);
}

async function leaveGame() {
    backgroundRequest++;
    current = null;
    currentOptions = [];
    sessionStorage.removeItem("selectedSaveId");
    showView("saves");
    await loadSaves();
}


// Jos istunto on vielä voimassa (esim. sivu päivitetty), jatketaan suoraan tallennuksiin.
(async function restoreSession() {
    try {
        const result = await api("/api/me");
        if (result.loggedIn) {
            await openSaves(result.username);
            return;
        }
    } catch (error) {
        // palvelin ei vastaa -> näytetään kirjautuminen
    }
    showView("auth");
})();