/** Hash router. Routes are plain names: #home, #spending, or #tx-2451 (name + "-" + arg). Back button works. */
export class Router {
  name = $state('');
  arg = $state<string | null>(null);
  constructor(private routes: string[], private fallback: string) {
    this.read();
    addEventListener('hashchange', () => this.read());
  }
  private read() {
    let h = ''; try { h = decodeURIComponent(location.hash.replace(/^#/, '')); } catch { h = ''; }
    const exact = this.routes.includes(h);
    const base = exact ? h : this.routes.filter((r) => h.startsWith(r + '-')).sort((a, b) => b.length - a.length)[0];
    this.name = base ?? this.fallback;
    this.arg = base && !exact ? h.slice(base.length + 1) : null;
  }
  href(name: string, arg?: string | number | null) { return '#' + name + (arg != null && arg !== '' ? '-' + arg : ''); }
  go(name: string, arg?: string | number | null, replace = false) {
    const h = this.href(name, arg);
    if (h === location.hash) return;
    if (replace) { history.replaceState(null, '', h); this.read(); } else location.hash = h;
  }
}
