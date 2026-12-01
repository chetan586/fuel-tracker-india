// =========================================
// 1. HTML ELEMENTS
// =========================================

const stateSelect = document.getElementById("state");
const citySelect = document.getElementById("city");
const otherCityInput = document.getElementById("otherCity");
const result = document.getElementById("result");
const priceButton = document.getElementById("priceButton");

let allCities = [];

const OTHER_CITY_VALUE = "__other__";


// =========================================
// 2. LOAD STATES
// =========================================

async function loadStates() {

    try {

        const response = await fetch("/api/states");

        if (!response.ok) {
            throw new Error("Unable to load states");
        }

        const states = await response.json();

        stateSelect.innerHTML =
            '<option value="">Select state</option>';

        states.forEach(state => {

            const option = document.createElement("option");

            option.value = state.value;
            option.textContent = state.name;

            stateSelect.appendChild(option);

        });

    } catch (error) {

        console.error("State error:", error);

        stateSelect.innerHTML =
            '<option value="">Failed to load states</option>';

    }

}


// =========================================
// 3. LOAD ALL CITIES
// =========================================

async function loadAllCities() {

    try {

        const response = await fetch("/api/cities");

        if (!response.ok) {
            throw new Error("Unable to load cities");
        }

        const cities = await response.json();

        allCities = Array.isArray(cities) ? cities : [];

        console.log("Cities loaded:", allCities.length);

    } catch (error) {

        console.error("City loading error:", error);

        allCities = [];

    }

}


// =========================================
// 4. POPULATE CITIES BASED ON STATE
// =========================================

function loadCitiesForSelectedState() {

    const selectedState =
        stateSelect.options[stateSelect.selectedIndex]?.text.trim();

    citySelect.innerHTML = "";

    otherCityInput.value = "";
    otherCityInput.style.display = "none";

    priceButton.disabled = true;

    result.innerHTML = "";

    if (!stateSelect.value) {

        citySelect.innerHTML =
            '<option value="">Select a state first</option>';

        citySelect.disabled = true;

        return;
    }

    citySelect.disabled = false;

    const filteredCities = allCities.filter(city => {

        return city.state?.trim().toLowerCase() ===
            selectedState.toLowerCase();

    });

    const defaultOption = document.createElement("option");

    defaultOption.value = "";
    defaultOption.textContent = filteredCities.length
        ? "Select your city"
        : "No cities available - choose Other City";

    citySelect.appendChild(defaultOption);


    // Add cities belonging to the selected state

    filteredCities.forEach(city => {

        const option = document.createElement("option");

        option.value = city.name;
        option.textContent = city.name;

        citySelect.appendChild(option);

    });


    // Add Other City option

    const otherOption = document.createElement("option");

    otherOption.value = OTHER_CITY_VALUE;
    otherOption.textContent = "Other City";

    citySelect.appendChild(otherOption);

}


// =========================================
// 5. STATE CHANGE EVENT
// =========================================

stateSelect.addEventListener("change", function () {

    loadCitiesForSelectedState();

});


// =========================================
// 6. CITY CHANGE EVENT
// =========================================

citySelect.addEventListener("change", function () {

    result.innerHTML = "";

    otherCityInput.value = "";
    otherCityInput.style.display = "none";

    if (citySelect.value === OTHER_CITY_VALUE) {

        otherCityInput.style.display = "block";

        priceButton.disabled = true;

        otherCityInput.focus();

        return;
    }

    priceButton.disabled =
        !citySelect.value || !stateSelect.value;

});


// =========================================
// 7. MANUAL CITY INPUT EVENT
// =========================================

otherCityInput.addEventListener("input", function () {

    const city = otherCityInput.value.trim();

    priceButton.disabled =
        !city || !stateSelect.value;

    result.innerHTML = "";

});


// =========================================
// 8. BUILD PRICE CARD
// =========================================

function priceCard(label, className, item) {

    const hasPrice =
        item &&
        item.price !== undefined &&
        item.price !== null;

    const amount = hasPrice
        ? String(item.price).replace(/^\s*₹\s*/, "")
        : "";

    return `
        <div class="price-card ${className}">

            <h3>${label}</h3>

            ${hasPrice
                ? `<p class="price">₹${escapeHTML(amount)}</p>
                   <p class="unit">per litre</p>`
                : `<p class="price unavailable">Not available</p>`}

        </div>
    `;

}


// =========================================
// 9. GET SELECTED CITY
// =========================================

function getSelectedCity() {

    if (citySelect.value === OTHER_CITY_VALUE) {

        return otherCityInput.value.trim();

    }

    return citySelect.value.trim();

}


// =========================================
// 10. GET PETROL AND DIESEL PRICES
// =========================================

async function getPrice() {

    const city = getSelectedCity();

    const state =
        stateSelect.options[stateSelect.selectedIndex]?.text;

    if (!city || !stateSelect.value) {

        result.innerHTML =
            '<p class="status error">Please select a state and city.</p>';

        return;
    }

    result.innerHTML =
        '<p class="status">Finding your district and fetching prices...</p>';

    priceButton.disabled = true;

    try {

        const response = await fetch(
            `/api/price?city=${encodeURIComponent(city)}&state=${encodeURIComponent(state)}`
        );

        const data = await response.json();

        if (!response.ok) {

            throw new Error(
                data.error || "Unable to fetch fuel prices"
            );

        }

        result.innerHTML = `

            <h3 class="result-head">
                ${escapeHTML(data.city)}
            </h3>

            <p class="result-meta">
                ${escapeHTML(data.district)} district,
                ${escapeHTML(data.state)}
            </p>

            <div class="price-grid">

                ${priceCard("Petrol", "petrol", data.petrol)}

                ${priceCard("Diesel", "diesel", data.diesel)}

            </div>

            <p class="price-note">
                Prices are based on the
                ${escapeHTML(data.district)} district rate.
            </p>

        `;

    } catch (error) {

        console.error("Price error:", error);

        result.innerHTML =
            `<p class="status error">${escapeHTML(error.message)}</p>`;

    } finally {

        priceButton.disabled = !getSelectedCity() ||
            !stateSelect.value;

    }

}


// =========================================
// 11. PREVENT HTML INJECTION
// =========================================

function escapeHTML(value) {

    return String(value).replace(/[&<>"']/g, character => ({

        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"

    })[character]);

}


// =========================================
// 12. BUTTON EVENT
// =========================================

priceButton.addEventListener("click", getPrice);


// Enter key for manual city input

otherCityInput.addEventListener("keydown", function (event) {

    if (event.key === "Enter" && !priceButton.disabled) {

        event.preventDefault();

        getPrice();

    }

});


// =========================================
// 13. START APPLICATION
// =========================================

async function initializeApp() {

    await Promise.all([
        loadStates(),
        loadAllCities()
    ]);

    // If a state was selected while data was loading,
    // populate its city list.

    if (stateSelect.value) {

        loadCitiesForSelectedState();

    }

}

initializeApp();