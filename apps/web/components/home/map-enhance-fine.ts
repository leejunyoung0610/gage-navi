/**
 * 데스크톱 조각 본체 (docs/40 §4.1 "T-125에서 정한 것"). `(hover: hover) and (pointer: fine)`에서만
 * `MapEnhance`가 `import()`로 불러온다. React 없이 서버가 그린 DOM에 붙는다.
 *
 * - 미리보기: 칸에 올리거나 포커스하면 칸 아래에 서버가 만든 글자(응답 값)를 보여 준다. 숫자를 만들지 않는다
 * - 화살표 이동: **지도 안에서만**(로빙 tabindex — 지도는 Tab 한 번으로 들어가고 나온다). 격자 칸 자리 기준
 * - 단축키: Ctrl+K(Mac은 ⌘K) → 주소 검색창. 전역 키 처리는 이것 하나뿐이고, 입력창·텍스트 영역에
 *   포커스가 있으면 동작하지 않는다. 한 글자 단축키는 두지 않는다(WCAG 2.1 기준 2.1.4)
 * - 측정(T-104)에 아무것도 보내지 않는다
 */
import type { TilePreview } from "@/lib/regions";

const MAP_SELECTOR = "[data-region-map]";
const TILE_SELECTOR = "a[data-code]";
const SEARCH_SELECTOR = '#address-search input[type="search"]';
const HINT_SELECTOR = "[data-shortcut-hint]";
const PREVIEW_ID = "region-preview";

interface Tile {
  el: HTMLElement;
  code: string;
  col: number;
  row: number;
}

/** Mac 계열이면 ⌘, 아니면 Ctrl */
export function isApplePlatform(nav: Pick<Navigator, "platform" | "userAgent">): boolean {
  return /Mac|iPhone|iPad|iPod/i.test(nav.platform || nav.userAgent);
}

/** 키 입력을 받는 자리(입력창·텍스트 영역·선택 상자·편집 가능 영역)인가 */
export function isEditable(target: EventTarget | null): boolean {
  if (!target || typeof (target as Element).closest !== "function") return false;
  const el = target as HTMLElement;
  if (el.isContentEditable) return true;
  return (
    el.closest("input, textarea, select, [contenteditable=''], [contenteditable='true']") !== null
  );
}

/** 단축키인가: Mac은 ⌘K, 그 밖은 Ctrl+K. 다른 수식 키가 섞이면 아니다 */
export function isSearchShortcut(event: KeyboardEvent, apple: boolean): boolean {
  if (event.key.toLowerCase() !== "k" || event.altKey || event.shiftKey) return false;
  return apple ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
}

function readTiles(map: Element): Tile[] {
  return Array.from(map.querySelectorAll<HTMLElement>(TILE_SELECTOR)).map((el) => ({
    el,
    code: el.dataset.code ?? "",
    col: Number(el.dataset.col),
    row: Number(el.dataset.row),
  }));
}

/** 화살표 방향의 다음 칸. 좌우는 같은 줄, 위아래는 가장 가까운 줄에서 열이 가장 가까운 칸 */
export function nextTile(tiles: readonly Tile[], from: Tile, key: string): Tile | null {
  if (key === "Home") return tiles[0] ?? null;
  if (key === "End") return tiles[tiles.length - 1] ?? null;
  if (key === "ArrowLeft" || key === "ArrowRight") {
    const step = key === "ArrowRight" ? 1 : -1;
    const row = tiles.filter((t) => t.row === from.row && (t.col - from.col) * step > 0);
    row.sort((a, b) => Math.abs(a.col - from.col) - Math.abs(b.col - from.col));
    return row[0] ?? null;
  }
  if (key === "ArrowUp" || key === "ArrowDown") {
    const step = key === "ArrowDown" ? 1 : -1;
    const ahead = tiles.filter((t) => (t.row - from.row) * step > 0);
    if (ahead.length === 0) return null;
    const nearestRow = ahead.reduce(
      (best, t) => (Math.abs(t.row - from.row) < Math.abs(best - from.row) ? t.row : best),
      ahead[0]!.row,
    );
    const row = ahead.filter((t) => t.row === nearestRow);
    row.sort((a, b) => Math.abs(a.col - from.col) - Math.abs(b.col - from.col) || a.col - b.col);
    return row[0] ?? null;
  }
  return null;
}

/** 조각을 붙인다. 떼는 함수를 돌려준다(화면이 다시 그려지면 다시 붙인다) */
export function attachFine(doc: Document, previews: readonly TilePreview[]): () => void {
  const cleanups: (() => void)[] = [];
  const win = doc.defaultView;
  const apple = win ? isApplePlatform(win.navigator) : false;

  // ---- 단축키 (전역 키 처리는 이것 하나) ----
  const search = doc.querySelector<HTMLInputElement>(SEARCH_SELECTOR);
  if (search) {
    const keys = apple ? "Meta+K" : "Control+K";
    search.setAttribute("aria-keyshortcuts", keys);
    const hint = doc.querySelector<HTMLElement>(HINT_SELECTOR);
    if (hint) {
      hint.textContent = `${apple ? "⌘K" : "Ctrl+K"}로 바로 찾기`;
      hint.classList.remove("hidden");
    }
    const onKey = (event: KeyboardEvent) => {
      if (!isSearchShortcut(event, apple) || isEditable(event.target)) return;
      event.preventDefault();
      search.focus();
      search.select();
    };
    doc.addEventListener("keydown", onKey);
    cleanups.push(() => {
      doc.removeEventListener("keydown", onKey);
      search.removeAttribute("aria-keyshortcuts");
      if (hint) {
        hint.textContent = "";
        hint.classList.add("hidden");
      }
    });
  }

  const map = doc.querySelector<HTMLElement>(MAP_SELECTOR);
  if (!map) return () => cleanups.forEach((fn) => fn());
  const tiles = readTiles(map);
  if (tiles.length === 0) return () => cleanups.forEach((fn) => fn());

  // ---- 로빙 tabindex (지도 안 화살표 이동) ----
  const current = tiles.find((t) => t.el.getAttribute("aria-current") === "true") ?? tiles[0]!;
  const setActive = (tile: Tile) => {
    for (const t of tiles) t.el.tabIndex = t === tile ? 0 : -1;
  };
  setActive(current);
  const onMapKey = (event: KeyboardEvent) => {
    const from = tiles.find((t) => t.el === event.target);
    if (!from) return;
    if (event.key === "Escape") {
      hide();
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const to = nextTile(tiles, from, event.key);
    if (!to) return;
    event.preventDefault();
    setActive(to);
    to.el.focus();
  };
  map.addEventListener("keydown", onMapKey);

  // ---- 미리보기 ----
  const byCode = new Map(previews.map((p) => [p.code, p.lines]));
  const box = doc.createElement("div");
  box.id = PREVIEW_ID;
  box.setAttribute("role", "tooltip");
  box.hidden = true;
  box.className =
    "bg-raised border-line text-ink pointer-events-none absolute z-30 w-max max-w-64 rounded-lg border px-3 py-2 text-sm shadow-md";
  (map.parentElement ?? map).append(box);

  const show = (tile: Tile) => {
    const lines = byCode.get(tile.code);
    if (!lines) return hide();
    box.replaceChildren(
      ...lines.map((line, i) => {
        const p = doc.createElement("p");
        p.textContent = line;
        if (i === 0) p.className = "font-bold";
        return p;
      }),
    );
    box.style.left = `${tile.el.parentElement?.offsetLeft ?? 0}px`;
    box.style.top = `${(tile.el.parentElement?.offsetTop ?? 0) + tile.el.offsetHeight + 4}px`;
    box.hidden = false;
    for (const t of tiles) t.el.removeAttribute("aria-describedby");
    tile.el.setAttribute("aria-describedby", PREVIEW_ID);
  };
  function hide() {
    box.hidden = true;
    for (const t of tiles) t.el.removeAttribute("aria-describedby");
  }
  const tileOf = (target: EventTarget | null) =>
    tiles.find((t) => target instanceof Node && t.el.contains(target)) ?? null;
  const onOver = (event: Event) => {
    const tile = tileOf(event.target);
    if (tile) show(tile);
  };
  const onFocus = (event: Event) => {
    const tile = tileOf(event.target);
    if (tile) {
      setActive(tile);
      show(tile);
    }
  };
  map.addEventListener("mouseover", onOver);
  map.addEventListener("mouseleave", hide);
  map.addEventListener("focusin", onFocus);
  map.addEventListener("focusout", hide);

  cleanups.push(() => {
    map.removeEventListener("keydown", onMapKey);
    map.removeEventListener("mouseover", onOver);
    map.removeEventListener("mouseleave", hide);
    map.removeEventListener("focusin", onFocus);
    map.removeEventListener("focusout", hide);
    for (const t of tiles) {
      t.el.removeAttribute("tabindex");
      t.el.removeAttribute("aria-describedby");
    }
    box.remove();
  });
  return () => cleanups.forEach((fn) => fn());
}
