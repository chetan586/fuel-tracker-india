const stateSelect = document.getElementById("state");
const citySelect = document.getElementById("city");
const citySuggestions = document.getElementById("citySuggestions");
const result = document.getElementById("result");
const priceButton = document.getElementById("priceButton");

let suggestionTimer;
let suggestionRequest = null;


// 1. Load States
async function loadStates() {

    try {

        const response = await fetch("/api/states");

        if (!response.ok) {
            throw new Error("Unable to load states");
        }

        const states = await response.json();

        stateSelect.innerHTML = '<option value="">Select state</option>';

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


// 2. Enable City Input When State Is Selected
stateSelect.addEventListener("change", function () {

    citySelect.value = "";

    citySelect.disabled = !stateSelect.value;

    citySelect.placeholder = stateSelect.value
        ? "Type your city name"
        : "Select a state first";

    citySuggestions.innerHTML = "";

    priceButton.disabled = true;

    result.innerHTML = "";

    if (suggestionRequest) {
        suggestionRequest.abort();
        suggestionRequest = null;
    }

    clearTimeout(suggestionTimer);

});


// 3. Get City Suggestions
async function loadCitySuggestions() {

    const query = citySelect.value.trim();

    const state = stateSelect.options[
        stateSelect.selectedIndex
    ]?.text;

    // Clear suggestions if fewer than 2 letters
    if (query.length < 2 || !stateSelect.value) {

        citySuggestions.innerHTML = "";

        return;
    }

    // Cancel previous request
    if (suggestionRequest) {
        suggestionRequest.abort();
    }

    suggestionRequest = new AbortController();

    try {

        const response = await fetch(
            `/api/location-suggestions?query=${encodeURIComponent(query)}&state=${encodeURIComponent(state)}`,
            {
                signal: suggestionRequest.signal
            }
        );

        if (!response.ok) {
            throw new Error("Unable to load suggestions");
        }

        const locations = await response.json();

        // Ignore results if input changed while fetching
        if (citySelect.value.trim() !== query) {
            return;
        }

        citySuggestions.innerHTML = "";

        locations.forEach(location => {

            const option = document.createElement("option");

            option.value = location.name;

            citySuggestions.appendChild(option);

        });

    } catch (error) {

        if (error.name !== "AbortError") {

            console.error("Suggestion error:", error);

        }

    }
}


// 4. City Input Event
citySelect.addEventListener("input", function () {

    const query = citySelect.value.trim();

    priceButton.disabled =
        !query || !stateSelect.value;

    result.innerHTML = "";

    clearTimeout(suggestionTimer);

    if (query.length < 2) {

        citySuggestions.innerHTML = "";

        if (suggestionRequest) {
            suggestionRequest.abort();
            suggestionRequest = null;
        }

        return;
    }

    // Wait 300ms before requesting suggestions
    suggestionTimer = setTimeout(
        loadCitySuggestions,
        300
    );

});


// 5. Build one pump-style price card
function priceCard(label, className, item) {

    const hasPrice = item && item.price !== undefined && item.price !== null;

    // Remove a leading rupee sign if the API already includes one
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


// 6. Get Petrol and Diesel Prices
async function getPrice() {

    const city = citySelect.value.trim();

    const state = stateSelect.options[
        stateSelect.selectedIndex
    ].text;

    if (!city || !stateSelect.value) {

        result.innerHTML =
            '<p class="status error">Select a state and enter a city.</p>';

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

            <h3 class="result-head">${escapeHTML(data.city)}</h3>

            <p class="result-meta">
                ${escapeHTML(data.district)} district, ${escapeHTML(data.state)}
            </p>

            <div class="price-grid">
                ${priceCard("Petrol", "petrol", data.petrol)}
                ${priceCard("Diesel", "diesel", data.diesel)}
            </div>

            <p class="price-note">
                Prices are based on the ${escapeHTML(data.district)} district rate.
            </p>

        `;

    } catch (error) {

        console.error("Price error:", error);

        result.innerHTML =
            `<p class="status error">${escapeHTML(error.message)}</p>`;

    } finally {

        priceButton.disabled = false;

    }
}


// 7. Prevent HTML Injection
function escapeHTML(value) {

    return String(value).replace(/[&<>"']/g, character => ({

        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"

    })[character]);

}


// 8. Button Event and Enter Key
priceButton.addEventListener("click", getPrice);

citySelect.addEventListener("keydown", function (event) {

    if (event.key === "Enter" && !priceButton.disabled) {
        event.preventDefault();
        getPrice();
    }

});


// 9. Start Application
loadStates();