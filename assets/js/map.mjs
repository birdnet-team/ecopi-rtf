// Small navigation helpers (loaded as an ES module by Dash from assets/).

// Leaflet map: clicking a recorder circle follows the dcc.Link inside its permanent "#N" tooltip,
// so circle and label navigate to the same recorder page (client-side, keeping the current locale).
window.ecopiMap = {
    openRecorder(e) {
        const tooltip = e.target.getTooltip && e.target.getTooltip();
        const link = tooltip && tooltip.getElement() && tooltip.getElement().querySelector("a[href]");
        if (link) link.click();
    },
};

// Scroll to the #fragment once the target exists. Dash renders pages after load and dcc.Link
// navigates via pushState, so the browser's own anchor scrolling never finds the element.
let scrolledTo = null;
function scrollToHash() {
    const hash = window.location.hash;
    if (hash.length < 2) {
        scrolledTo = null;
        return;
    }
    const key = window.location.pathname + hash;
    if (key === scrolledTo) return;
    const target = document.getElementById(decodeURIComponent(hash.slice(1)));
    if (target) {
        scrolledTo = key;
        target.scrollIntoView({ behavior: "instant" });
        followLayout(target);
    }
}

// Images above the target load after the first scroll and push it down: keep it in view for a few
// seconds while the page grows, unless the user starts scrolling themselves.
function followLayout(target) {
    const observer = new ResizeObserver(() => target.scrollIntoView({ behavior: "instant" }));
    const stop = () => observer.disconnect();
    observer.observe(document.body);
    setTimeout(stop, 3000);
    ["wheel", "touchstart", "keydown"].forEach((type) => window.addEventListener(type, stop, { once: true }));
}
new MutationObserver(scrollToHash).observe(document.body, { childList: true, subtree: true });
window.addEventListener("_dashprivate_pushstate", () => {
    scrolledTo = null;
    setTimeout(scrollToHash, 0);
});
