export class TileCache {
  private items = new Map<string, HTMLImageElement>();
  private pending = new Set<string>();
  private failed = new Set<string>();
  failures = 0;

  constructor(
    private onChange: () => void,
    private onFailure: () => void,
    private limit = 600
  ) {}

  get(url: string): HTMLImageElement | null {
    const hit = this.items.get(url);
    if (hit) {
      this.items.delete(url);
      this.items.set(url, hit);
      return hit.complete && hit.naturalWidth > 0 ? hit : null;
    }
    if (this.pending.has(url) || this.failed.has(url)) return null;
    this.pending.add(url);
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => {
      this.pending.delete(url);
      this.onChange();
    };
    img.onerror = () => {
      this.pending.delete(url);
      this.items.delete(url);
      this.failed.add(url);
      this.failures += 1;
      this.onFailure();
    };
    img.src = url;
    this.items.set(url, img);
    if (this.items.size > this.limit) {
      const oldest = this.items.keys().next().value as string;
      this.items.delete(oldest);
    }
    return null;
  }

  clear() {
    this.items.clear();
    this.pending.clear();
    this.failed.clear();
    this.failures = 0;
  }
}
