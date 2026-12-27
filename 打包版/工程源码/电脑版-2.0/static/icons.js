const shapes = {
  search:'<circle cx="10.5" cy="10.5" r="7.3"/><path d="m16 16 5 5"/>',
  heart:'<path d="M12 21 4 13C-2 6.5 6 0 12 6.5 18 0 26 6.5 20 13z"/>',
  liked:'<path fill="currentColor" d="M12 21 4 13C-2 6.5 6 0 12 6.5 18 0 26 6.5 20 13z"/>',
  prev:'<path fill="currentColor" d="M18 5v14L7 12z"/><path stroke-width="2.6" d="M5 5v14"/>',
  next:'<path fill="currentColor" d="M6 5v14l11-7z"/><path stroke-width="2.6" d="M19 5v14"/>',
  play:'<path fill="currentColor" d="M7 4.8v14.4a.8.8 0 0 0 1.2.7l11.6-7.2a.8.8 0 0 0 0-1.4L8.2 4.1a.8.8 0 0 0-1.2.7Z"/>',
  pause:'<path stroke-width="4.2" d="M8 5v14M16 5v14"/>',
  stop:'<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/>',
  shuffle:'<path d="M3 6h2c5 0 8 12 13 12h3m-3-3 3 3-3 3M3 18h2c2 0 3.5-2 5-4m4-5c2-3 3-3 5-3h2m-3-3 3 3-3 3"/>',
  repeat:'<path d="M3 11V9a3 3 0 0 1 3-3h14l-3-3m0 6 3-3M21 13v2a3 3 0 0 1-3 3H4l3 3m0-6-3 3"/>',
  one:'<path d="M3 11V9a3 3 0 0 1 3-3h14l-3-3m0 6 3-3M21 13v2a3 3 0 0 1-3 3H4l3 3m0-6-3 3m7-7 1.5-1v5"/>',
  sequence:'<path d="M3 6h17M3 12h12M3 18h9m4-2 5 2-5 2z"/>',
  settings:'<path d="M4 6h6m4 0h6M4 12h12m4 0h0M4 18h3m4 0h9"/><circle cx="12" cy="6" r="2"/><circle cx="18" cy="12" r="2"/><circle cx="9" cy="18" r="2"/>',
  queue:'<path d="M3 5h18M3 11h11M3 17h8m5-4 6 4-6 4z"/>',
  list:'<path d="M3 5h14M3 11h8m-8 6h5m7 0V9l6-1v3"/><ellipse cx="12" cy="18" rx="3" ry="2.5"/>',
  add:'<path d="M3 5h16M3 11h10M3 17h7m8-4v8m-4-4h8"/>',
  plus:'<path d="M5 12h14M12 5v14"/>',
  minus:'<path d="M5 12h14"/>',
  window:'<rect x="5" y="5" width="14" height="14" rx="2"/>',
  x:'<path d="m6 6 12 12M18 6 6 18"/>',
  download:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
  folder:'<path d="M2 7a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM3 10h18"/>',
  history:'<path d="M3 4v5h5M3 9a9 9 0 1 1 .4 7m8.6-9v5l3 2"/>',
  time:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  disc:'<circle cx="12" cy="12" r="9.5"/><circle cx="12" cy="12" r="2.6"/><path d="M6 12a6 6 0 0 1 6-6m6 6a6 6 0 0 1-6 6"/>',
  mic:'<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 1 0 14 0M12 18v4m-4 0h8"/>',
  left:'<path d="m15 6-6 6 6 6"/>',
  right:'<path d="m9 6 6 6-6 6"/>',
  up:'<path d="m6 15 6-6 6 6"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  moon:'<path d="M21 13A9 9 0 0 1 11 3 9 9 0 1 0 21 13z"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  source:'<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
  filter:'<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
  more:'<g fill="currentColor"><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></g>',
  volume:'<path d="M3 9h4l5-4v14l-5-4H3zM16 9a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12"/>',
  muted:'<path d="M3 9h4l5-4v14l-5-4H3zM17 10l5 5m-5 0 5-5"/>',
  check:'<path stroke-width="2.4" d="M4 12l5 5L20 6"/>',
  edit:'<path d="m15 5 4 4M3 21l5-1L21 7l-4-4L4 16z"/>',
  trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
  refresh:'<path d="M4 10a8 8 0 0 1 14-4l2 2m0-5v5h-5M20 14a8 8 0 0 1-14 4l-2-2m0 5v-5h5"/>',
  lyrics:'<path d="M4 5h16M4 10h12M4 15h16M4 20h8"/>',
  sort:'<path d="M4 6h9m-9 6h7m-7 6h5M18 3v17m-4-4 4 4 4-4"/>',
  sound:'<path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/>'
};

export function icon(name, size = 18) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">${shapes[name] || shapes.disc}</svg>`;
}
export function iconsInit() {
  for (const el of document.querySelectorAll("[data-icon]")) el.innerHTML = icon(el.dataset.icon);
}
