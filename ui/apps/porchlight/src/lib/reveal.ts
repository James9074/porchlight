/** After a move: bring the section with this heading into view and hand it the keyboard. */
export function reveal(head: string, tries = 24): void {
  const h = [...document.querySelectorAll<HTMLElement>('#shell h1, #shell h2, #shell h3')].find((x) => x.textContent?.trim().startsWith(head) && x.offsetParent !== null && !x.closest('[inert]'));
  if (!h) { if (tries > 0) setTimeout(() => reveal(head, tries - 1), 50); return; }
  setTimeout(() => { h.tabIndex = -1; h.scrollIntoView({ block: 'start' }); h.focus({ preventScroll: true }); }, 80);
}
