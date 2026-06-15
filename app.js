const API_BASE = "";
const STORE = {
  catalog: "animehub.catalog.v2",
  lastWatch: "animehub.lastWatch.v2",
  details: "animehub.details.v2",
  token: "animehub.token.v1",
  user: "animehub.user.v1",
};

const FALLBACK = [
  { id: "16498", id_type: "shikimori", title: "Атака титанов", title_orig: "Shingeki no Kyojin", year: 2013, episodes: 25, score: "8.5" },
  { id: "1535", id_type: "shikimori", title: "Тетрадь смерти", title_orig: "Death Note", year: 2006, episodes: 37, score: "8.6" },
  { id: "269", id_type: "shikimori", title: "Блич", title_orig: "Bleach", year: 2004, episodes: 366, score: "8.0" },
  { id: "20", id_type: "shikimori", title: "Наруто", title_orig: "Naruto", year: 2002, episodes: 220, score: "8.0" },
  { id: "21", id_type: "shikimori", title: "Ван Пис", title_orig: "One Piece", year: 1999, episodes: 1100, score: "8.7" },
];

const searchForm = document.querySelector("#searchForm");
const searchInput = document.querySelector("#searchInput");
const searchResults = document.querySelector("#searchResults");
const searchModal = document.querySelector("#searchModal");
const closeSearch = document.querySelector("#closeSearch");
const modalSearchForm = document.querySelector("#modalSearchForm");
const modalSearchInput = document.querySelector("#modalSearchInput");
const searchModalResults = document.querySelector("#searchModalResults");
const popularGrid = document.querySelector("#popularGrid");
const newGrid = document.querySelector("#newGrid");
const relatedGrid = document.querySelector("#relatedGrid");
const continueWatch = document.querySelector("#continueWatch");
const homePage = document.querySelector(".home-page");
const detailPage = document.querySelector("#detailPage");
const reloadCatalog = document.querySelector("#reloadCatalog");
const backToCatalog = document.querySelector("#backToCatalog");
const seasonRow = document.querySelector("#seasonRow");

const profilePoster = document.querySelector("#profilePoster");
const profileTitle = document.querySelector("#profileTitle");
const crumbTitle = document.querySelector("#crumbTitle");
const profileSubtitle = document.querySelector("#profileSubtitle");
const profileDescription = document.querySelector("#profileDescription");
const profileScore = document.querySelector("#profileScore");
const profileScoreChip = document.querySelector("#profileScoreChip");
const profileYearChip = document.querySelector("#profileYearChip");
const profileDurationChip = document.querySelector("#profileDurationChip");
const profileKind = document.querySelector("#profileKind");
const profileSeasonChip = document.querySelector("#profileSeasonChip");
const profileSeriesChip = document.querySelector("#profileSeriesChip");
const profileGenres = document.querySelector("#profileGenres");
const profileStudio = document.querySelector("#profileStudio");
const profileStatus = document.querySelector("#profileStatus");
const profileVotes = document.querySelector("#profileVotes");
const currentEpisodeTitle = document.querySelector("#currentEpisodeTitle");
const episodeList = document.querySelector("#episodeList");
const kodikFrame = document.querySelector("#kodikFrame");
const openKodikLink = document.querySelector("#openKodikLink");
const openKodikLinkTop = document.querySelector("#openKodikLinkTop");
const playerStatus = document.querySelector("#playerStatus");
const scrollToPlayer = document.querySelector("#scrollToPlayer");
const authOpen = document.querySelector("#authOpen");
const authModal = document.querySelector("#authModal");
const authClose = document.querySelector("#authClose");
const authForm = document.querySelector("#authForm");
const authUsername = document.querySelector("#authUsername");
const authEmail = document.querySelector("#authEmail");
const authPassword = document.querySelector("#authPassword");
const authStatus = document.querySelector("#authStatus");

let selectedAnime = null;
let selectedEpisode = 1;
let catalogItems = [];
let currentSeasons = [];
let activeSeasonIndex = 0;
let authToken = localStorage.getItem(STORE.token) || "";
let authUser = loadLocal(STORE.user, null);

function loadLocal(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) || fallback;
  } catch {
    return fallback;
  }
}

function saveLocal(key, value) {
  localStorage.setItem(key, JSON.stringify(value));
}

async function requestJson(path) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
  });
  const data = await response.json();
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

async function postJson(path, payload) {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
    },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function normalizeAnime(item) {
  return {
    id: String(item.id || ""),
    id_type: item.id_type || "shikimori",
    title: item.title || item.russian || "Аниме",
    original: item.title_orig || item.title_romaji || item.title_english || item.original || "",
    year: item.year || "",
    poster: item.poster || "",
    episodes: Number(item.series_count || item.episodes || 1),
    score: item.score || "-",
    kind: item.raw_type || item.kind || "TV Сериал",
    description: item.description || "",
    genres: item.genres || [],
    studio: item.studio || "",
    status: item.status || "",
    duration: item.duration || "",
  };
}

function cleanDescription(text) {
  return String(text || "Описание пока не найдено.")
    .replace(/<[^>]*>/g, "")
    .replace(/\[[^\]]+\]/g, "")
    .replace(/\s+\n/g, "\n")
    .trim();
}

function posterFallback() {
  const box = document.createElement("div");
  box.className = "poster-fallback";
  box.textContent = "A";
  return box;
}

function imageOrFallback(anime) {
  if (!anime.poster) return posterFallback();
  const img = document.createElement("img");
  img.src = anime.poster;
  img.referrerPolicy = "no-referrer";
  img.alt = anime.title;
  img.loading = "lazy";
  img.onerror = () => {
    if (!img.dataset.proxied) {
      img.dataset.proxied = "1";
      img.src = `/api/image?url=${encodeURIComponent(anime.poster)}`;
    } else {
      img.replaceWith(posterFallback());
    }
  };
  return img;
}

function createPosterCard(raw, variant = "poster") {
  const anime = normalizeAnime(raw);
  const card = document.createElement("article");
  card.className = variant === "mini" ? "mini-card" : "poster-card";
  card.append(imageOrFallback(anime));
  if (variant === "mini") {
    card.insertAdjacentHTML("beforeend", `<div><span>★ ${anime.score || "-"}</span><strong>${anime.title}</strong><small>${anime.year || "Сезон 1"}</small></div>`);
  } else {
    card.insertAdjacentHTML(
      "beforeend",
      `<span class="badge">${anime.episodes || "?"} серия</span><span class="rating">NEW</span><strong>${anime.title}</strong><small>${anime.original || `Сезон ${anime.year || 1}`}</small>`,
    );
  }
  card.addEventListener("click", () => openAnime(anime));
  return card;
}

function renderCatalog(items) {
  catalogItems = items.map(normalizeAnime);
  saveLocal(STORE.catalog, { savedAt: Date.now(), items: catalogItems });
  newGrid.innerHTML = "";
  popularGrid.innerHTML = "";
  catalogItems.slice(0, 5).forEach((item, index) => {
    const card = createPosterCard({ ...item, episodes: index + 1 });
    newGrid.append(card);
  });
  catalogItems.slice(5, 11).forEach((item) => popularGrid.append(createPosterCard(item)));
  renderContinue();
}

function renderSearchResults(items, target = searchResults) {
  target.innerHTML = "";
  if (!items.length) {
    target.innerHTML = '<p class="player-status">Ничего не найдено.</p>';
    return;
  }
  items.map(normalizeAnime).forEach((item) => target.append(createPosterCard(item, "mini")));
}

async function loadCatalog(force = false) {
  const cached = loadLocal(STORE.catalog, null);
  if (!force && cached?.items?.length) {
    renderCatalog(cached.items);
  } else {
    newGrid.innerHTML = '<p class="player-status">Загружаем Shikimori...</p>';
  }
  try {
    const data = await requestJson("/api/catalog?order=popularity&limit=14");
    renderCatalog(data.results || []);
  } catch {
    if (!cached?.items?.length) renderCatalog(FALLBACK);
  }
}

function renderContinue() {
  const last = loadLocal(STORE.lastWatch, null);
  if (!last?.anime) return;
  const anime = normalizeAnime(last.anime);
  continueWatch.innerHTML = "";
  const cover = document.createElement("div");
  cover.className = "progress-cover";
  cover.append(imageOrFallback(anime));
  continueWatch.append(cover);
  continueWatch.insertAdjacentHTML(
    "beforeend",
    `<div><h3>${anime.title}</h3><p>${last.seasonLabel || "Сезон 1"}, ${last.episode || 1} серия</p><div class="progress-line"><span style="width:62%"></span></div></div><button type="button" class="round-play">▶</button>`,
  );
  continueWatch.onclick = () => openAnime(anime, { episode: last.episode || 1, seasonIndex: last.seasonIndex || 0 });
}

async function searchAnime(query, target = searchResults) {
  const value = query.trim();
  if (value.length < 2) {
    renderSearchResults([], target);
    return;
  }
  target.innerHTML = '<p class="player-status">Ищем через Kodik...</p>';
  try {
    const data = await requestJson(`/api/search?q=${encodeURIComponent(value)}`);
    renderSearchResults(data.results || [], target);
  } catch {
    const needle = value.toLowerCase();
    renderSearchResults(catalogItems.filter((item) => `${item.title} ${item.original}`.toLowerCase().includes(needle)), target);
  }
}

function openSearchModal() {
  searchModal.hidden = false;
  modalSearchInput.value = searchInput.value || "";
  if (!searchModalResults.children.length) {
    renderSearchResults(catalogItems.slice(0, 6), searchModalResults);
  }
  window.setTimeout(() => modalSearchInput.focus(), 30);
}

function closeSearchModal() {
  searchModal.hidden = true;
}

function showDetail() {
  closeSearchModal();
  homePage.hidden = true;
  detailPage.hidden = false;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function showHome() {
  detailPage.hidden = true;
  homePage.hidden = false;
  history.pushState({}, "", "/");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function openAnime(rawAnime, options = {}) {
  selectedAnime = normalizeAnime(rawAnime);
  selectedEpisode = options.episode || 1;
  activeSeasonIndex = options.seasonIndex || 0;
  if (!options.skipHistory) {
    history.pushState({}, "", `/?anime=${selectedAnime.id_type}:${selectedAnime.id}`);
  }
  showDetail();
  renderAnime(selectedAnime);

  const detailsStore = loadLocal(STORE.details, {});
  const detailKey = `${selectedAnime.id_type}:${selectedAnime.id}`;
  if (detailsStore[detailKey]) {
    selectedAnime = normalizeAnime({ ...selectedAnime, ...detailsStore[detailKey] });
    renderAnime(selectedAnime);
  }

  try {
    const data = await requestJson(`/api/anime/${selectedAnime.id_type}/${selectedAnime.id}`);
    selectedAnime = normalizeAnime({ ...selectedAnime, ...data.anime });
    detailsStore[detailKey] = selectedAnime;
    saveLocal(STORE.details, detailsStore);
    renderAnime(selectedAnime);
  } catch {
    renderAnime(selectedAnime);
  }

  await loadSeasons();
  renderRelated();
  await setEpisode(selectedEpisode);
}

async function loadSeasons() {
  try {
    const data = await requestJson(`/api/seasons/${selectedAnime.id_type}/${selectedAnime.id}?title=${encodeURIComponent(selectedAnime.title)}`);
    currentSeasons = (data.seasons || []).map((season) => ({
      ...season,
      id: String(season.id || selectedAnime.id),
      id_type: season.id_type || selectedAnime.id_type,
      title: season.title || selectedAnime.title,
      label: season.label || season.title || "Сезон 1",
      series_count: Number(season.series_count || selectedAnime.episodes || 1),
    }));
  } catch {
    currentSeasons = [{ ...selectedAnime, label: "Сезон 1", series_count: selectedAnime.episodes }];
  }
  const matching = currentSeasons.findIndex((season) => season.id === selectedAnime.id && season.id_type === selectedAnime.id_type);
  activeSeasonIndex = activeSeasonIndex >= 0 && activeSeasonIndex < currentSeasons.length ? activeSeasonIndex : Math.max(matching, 0);
  await applySeason(activeSeasonIndex, false);
}

async function applySeason(index, shouldLoad = true) {
  const season = currentSeasons[index];
  if (!season) return;
  activeSeasonIndex = Number(index);
  if (shouldLoad && (season.id !== selectedAnime.id || season.id_type !== selectedAnime.id_type)) {
    selectedAnime = normalizeAnime({ ...selectedAnime, ...season, episodes: season.series_count });
    selectedEpisode = 1;
    renderAnime(selectedAnime);
    try {
      const data = await requestJson(`/api/anime/${selectedAnime.id_type}/${selectedAnime.id}`);
      selectedAnime = normalizeAnime({ ...selectedAnime, ...data.anime, title: season.title || data.anime.title });
      renderAnime(selectedAnime);
    } catch {
      renderAnime(selectedAnime);
    }
  } else {
    selectedAnime = normalizeAnime({ ...selectedAnime, episodes: season.series_count || selectedAnime.episodes });
  }
  renderSeasons();
  updateSeasonActive();
  renderEpisodes();
  if (shouldLoad) {
    await setEpisode(1);
    updateSeasonActive();
  }
}

function renderSeasons() {
  seasonRow.innerHTML = "";
  currentSeasons.forEach((season, index) => {
    const button = document.createElement("button");
    button.className = `season-pill${index === activeSeasonIndex ? " is-active" : ""}`;
    button.type = "button";
    button.dataset.seasonIndex = String(index);
    button.textContent = season.label || `Сезон ${index + 1}`;
    button.addEventListener("click", () => applySeason(index, true));
    seasonRow.append(button);
  });
  profileSeasonChip.textContent = `${currentSeasons.length || 1} сезон`;
}

function updateSeasonActive() {
  seasonRow.querySelectorAll(".season-pill").forEach((button) => {
    button.classList.toggle("is-active", Number(button.dataset.seasonIndex) === activeSeasonIndex);
  });
}

function renderAnime(anime) {
  crumbTitle.textContent = anime.title;
  profileTitle.textContent = anime.title;
  profileSubtitle.textContent = [anime.original, anime.year].filter(Boolean).join(" / ");
  profileDescription.textContent = cleanDescription(anime.description);
  profileScore.textContent = anime.score || "-";
  profileScoreChip.textContent = `★ ${anime.score || "-"}`;
  profileYearChip.textContent = anime.year || "-";
  profileDurationChip.textContent = anime.duration ? `${anime.duration} мин.` : "24 мин.";
  profileKind.textContent = anime.kind || "TV Сериал";
  profileSeriesChip.textContent = `${anime.episodes || 1} серий`;
  profileGenres.textContent = Array.isArray(anime.genres) && anime.genres.length ? anime.genres.slice(0, 4).join(", ") : "-";
  profileStudio.textContent = anime.studio || "-";
  profileStatus.textContent = anime.status || "-";
  profileVotes.textContent = anime.score && anime.score !== "-" ? "по данным Shikimori / AniList" : "оценки зрителей";
  profilePoster.innerHTML = "";
  profilePoster.append(imageOrFallback(anime));
}

function renderAuth() {
  authOpen.textContent = authUser?.username || "Войти";
}

function renderEpisodes() {
  const amount = Math.max(1, Math.min(Number(selectedAnime.episodes) || 1, 24));
  episodeList.innerHTML = "";
  for (let index = 1; index <= amount; index += 1) {
    const card = document.createElement("button");
    card.className = `episode-card${index === selectedEpisode ? " is-active" : ""}`;
    card.type = "button";
    card.innerHTML = `<span class="play-dot">▶</span><strong>${index} серия</strong><small>${episodeTitle(index)}</small>`;
    card.addEventListener("click", () => setEpisode(index));
    episodeList.append(card);
  }
}

function episodeTitle(index) {
  const names = ["Рёмэн Сукуна", "Для себя", "Девушка из стали", "Начало послушания", "Проклятый плод", "После дождя"];
  return names[index - 1] || "Смотреть онлайн";
}

async function setEpisode(episode) {
  selectedEpisode = episode;
  currentEpisodeTitle.textContent = `${episode} серия - ${selectedAnime.title}`;
  episodeList.querySelectorAll(".episode-card").forEach((button, index) => {
    button.classList.toggle("is-active", index + 1 === episode);
  });
  saveLocal(STORE.lastWatch, {
    anime: selectedAnime,
    episode,
    seasonIndex: activeSeasonIndex,
    seasonLabel: currentSeasons[activeSeasonIndex]?.label || "Сезон 1",
    updatedAt: Date.now(),
  });
  renderContinue();
  if (authToken) {
    postJson("/api/me/history", {
      id: selectedAnime.id,
      id_type: selectedAnime.id_type,
      title: selectedAnime.title,
      poster: selectedAnime.poster,
      episode,
      season_label: currentSeasons[activeSeasonIndex]?.label || "Сезон 1",
    }).catch(() => {});
  }

  playerStatus.textContent = "Загружаю Kodik iframe...";
  try {
    const data = await requestJson(`/api/embed/${selectedAnime.id_type}/${selectedAnime.id}?episode=${episode}`);
    kodikFrame.src = "about:blank";
    requestAnimationFrame(() => {
      kodikFrame.src = data.embed_url;
    });
    openKodikLink.href = data.embed_url;
    openKodikLinkTop.href = data.embed_url;
    playerStatus.textContent = "Плеер загружен через backend Kodik.";
  } catch (error) {
    playerStatus.textContent = `Не удалось загрузить плеер: ${error.message}`;
  }
}

function renderRelated() {
  relatedGrid.innerHTML = "";
  catalogItems
    .filter((item) => item.id !== selectedAnime.id)
    .slice(0, 6)
    .forEach((item) => relatedGrid.append(createPosterCard(item, "mini")));
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  openSearchModal();
});
authOpen.addEventListener("click", () => {
  authModal.hidden = false;
  authStatus.textContent = authUser ? `Вы вошли как ${authUser.username}` : "";
});
authClose.addEventListener("click", () => {
  authModal.hidden = true;
});
authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const mode = event.submitter?.dataset.mode || "login";
  authStatus.textContent = "Сохраняю...";
  try {
    const data = mode === "register"
      ? await postJson("/api/auth/register", {
          username: authUsername.value.trim(),
          email: authEmail.value.trim(),
          password: authPassword.value,
        })
      : await postJson("/api/auth/login", {
          login: authUsername.value.trim() || authEmail.value.trim(),
          password: authPassword.value,
        });
    authToken = data.token;
    authUser = data.user;
    localStorage.setItem(STORE.token, authToken);
    saveLocal(STORE.user, authUser);
    renderAuth();
    authStatus.textContent = `Готово, ${authUser.username}`;
    window.setTimeout(() => { authModal.hidden = true; }, 700);
  } catch (error) {
    authStatus.textContent = error.message;
  }
});
openKodikLink.addEventListener("click", () => {
  if (!authToken || !selectedAnime) return;
  postJson("/api/me/favorites", {
    id: selectedAnime.id,
    id_type: selectedAnime.id_type,
    title: selectedAnime.title,
    poster: selectedAnime.poster,
  }).catch(() => {});
});
searchInput.addEventListener("focus", openSearchModal);
searchInput.addEventListener("click", openSearchModal);
modalSearchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  searchInput.value = modalSearchInput.value;
  searchAnime(modalSearchInput.value, searchModalResults);
});
modalSearchInput.addEventListener("input", () => {
  window.clearTimeout(modalSearchInput._timer);
  modalSearchInput._timer = window.setTimeout(() => {
    if (modalSearchInput.value.trim().length >= 2) {
      searchAnime(modalSearchInput.value, searchModalResults);
    }
  }, 350);
});
closeSearch.addEventListener("click", closeSearchModal);
window.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !searchModal.hidden) closeSearchModal();
});
reloadCatalog.addEventListener("click", () => loadCatalog(true));
backToCatalog.addEventListener("click", (event) => {
  event.preventDefault();
  showHome();
});
scrollToPlayer.addEventListener("click", () => {
  document.querySelector(".player-card").scrollIntoView({ behavior: "smooth", block: "start" });
});
document.querySelectorAll("[data-scroll]").forEach((button) => {
  button.addEventListener("click", () => document.querySelector(button.dataset.scroll)?.scrollIntoView({ behavior: "smooth" }));
});
window.addEventListener("popstate", () => {
  if (!new URLSearchParams(location.search).get("anime")) showHome();
});

async function boot() {
  await loadCatalog();
  const direct = new URLSearchParams(location.search).get("anime");
  if (direct && direct.includes(":")) {
    const [idType, id] = direct.split(":");
    const fromCatalog = catalogItems.find((item) => item.id_type === idType && item.id === id);
    await openAnime(fromCatalog || { id, id_type: idType, title: "Аниме" }, { skipHistory: true });
  }
}

boot();
renderAuth();
