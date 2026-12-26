import json
import math
from datetime import datetime
from html import escape

PAGE_REFRESH_SECONDS = 30

BANDS = (
    (20, 'Excellent', '#3DDC97'),
    (35, 'Good', '#F2D43D'),
    (55, 'Moderate', '#F59342'),
)
POOR = ('Poor', '#EF5350')
QUIET = '#5c564c'
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')

CSS = """
:root {
  color-scheme: light;
  --ink: #1d1d1f;
  --muted: #86868b;
  --sep: rgba(60, 60, 67, 0.12);
  --paper: #f5f5f7;
  --card: #ffffff;
  --band: #8e8e93;
  --font: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  color: var(--ink);
  font-family: var(--font);
  line-height: 1.35;
  background:
    radial-gradient(ellipse 70% 36% at 50% 0%, color-mix(in srgb, var(--band) 22%, transparent), transparent 72%),
    var(--paper);
  -webkit-font-smoothing: antialiased;
}
main { max-width: 680px; margin: 0 auto; padding: 36px 20px 64px; }
header { text-align: center; }
h1 { margin: 0; font-size: 28px; font-weight: 650; letter-spacing: -0.025em; }
.age { margin: 4px 0 0; color: var(--muted); font-size: 15px; font-weight: 500; }
.banner { border-radius: 16px; padding: 14px 16px; margin: 20px 0 0; font-size: 15px; text-align: center; }
.banner.down { background: #fff; color: #1d1d1f; box-shadow: 0 0 0 0.5px var(--sep); }
.banner.down strong { color: #ff3b30; font-weight: 600; }
.banner.warn { background: #fff8e8; color: #6d5314; }
.orb-wrap { position: relative; display: flex; justify-content: center; margin: 28px 0 36px; }
.halo {
  position: absolute;
  top: 50%;
  left: 50%;
  width: min(380px, 96vw);
  aspect-ratio: 1;
  translate: -50% -50%;
  border-radius: 50%;
  background: radial-gradient(circle, color-mix(in srgb, var(--band) 58%, transparent) 0%, transparent 66%);
  animation: glow 4.8s ease-in-out infinite;
  pointer-events: none;
}
.orb {
  position: relative;
  z-index: 1;
  width: min(228px, 62vw);
  aspect-ratio: 1;
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  background:
    radial-gradient(circle at 34% 26%, rgba(255, 255, 255, .92), rgba(255, 255, 255, 0) 32%),
    radial-gradient(circle at 50% 64%, color-mix(in srgb, var(--band) 28%, white) 0%, var(--band) 52%, color-mix(in srgb, var(--band) 72%, #1d1d1f) 100%);
  box-shadow:
    inset 0 -18px 22px rgba(0, 0, 0, .14),
    inset 0 10px 16px rgba(255, 255, 255, .55),
    0 18px 40px rgba(0, 0, 0, .08);
}
.orb b {
  color: #1d1d1f;
  font-size: clamp(64px, 15vw, 84px);
  font-weight: 600;
  letter-spacing: -0.045em;
  line-height: .85;
  font-variant-numeric: tabular-nums;
}
.orb .unit { margin-top: 8px; color: rgba(29, 29, 31, .62); font-size: 12px; font-weight: 600; letter-spacing: .04em; }
.orb .band-name { margin: 1px 0 0; color: #1d1d1f; font-size: 15px; font-weight: 600; letter-spacing: -0.01em; }
.orb.stale { filter: saturate(.6) brightness(1.05); }
.orb-wrap:has(.stale) .halo { animation: none; opacity: .28; }
@keyframes glow {
  0%, 100% { scale: .9; opacity: .45; }
  50% { scale: 1; opacity: .9; }
}
.group {
  background: var(--card);
  border-radius: 18px;
  box-shadow: 0 0 0 0.5px var(--sep);
  overflow: hidden;
}
.group .row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 16px;
  padding: 13px 16px;
  border-top: 0.5px solid var(--sep);
}
.group .row:first-child { border-top: 0; }
.group span { color: var(--ink); font-size: 17px; }
.group strong { color: var(--muted); font-size: 17px; font-weight: 400; font-variant-numeric: tabular-nums; }
.group .bad strong { color: #ff3b30; font-weight: 500; }
.history { margin-top: 32px; }
.tabs {
  display: flex;
  gap: 2px;
  padding: 3px;
  background: rgba(118, 118, 128, 0.12);
  border-radius: 12px;
}
.tabs button {
  flex: 1;
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: 13px;
  font-weight: 590;
  letter-spacing: -0.01em;
  padding: 7px 4px;
  border-radius: 9px;
  cursor: pointer;
}
html[data-series="pm25"] .tabs [data-tab="pm25"],
html:not([data-series]) .tabs [data-tab="pm25"],
html[data-series="temperature"] .tabs [data-tab="temperature"],
html[data-series="humidity"] .tabs [data-tab="humidity"],
html[data-series="motor_rpm"] .tabs [data-tab="motor_rpm"] {
  background: #fff;
  box-shadow: 0 3px 8px rgba(0, 0, 0, 0.08), 0 0 0 0.5px rgba(0, 0, 0, 0.04);
}
.series { display: none; }
html[data-series="pm25"] .series-pm25,
html:not([data-series]) .series-pm25,
html[data-series="temperature"] .series-temperature,
html[data-series="humidity"] .series-humidity,
html[data-series="motor_rpm"] .series-motor_rpm { display: block; }
section.chart { margin-top: 22px; }
section.chart h2 { margin: 0 0 8px 4px; font-size: 22px; font-weight: 650; letter-spacing: -0.02em; }
section.chart h2 small { margin-left: 8px; color: var(--muted); font-size: 15px; font-weight: 500; letter-spacing: 0; }
.chart-card { position: relative; background: var(--card); border-radius: 18px; box-shadow: 0 0 0 0.5px var(--sep); padding: 8px 4px 2px; }
.chart-card svg { display: block; touch-action: pan-y; }
.tip {
  position: absolute;
  z-index: 2;
  pointer-events: none;
  transform: translate(-50%, calc(-100% - 10px));
  background: rgba(29, 29, 31, 0.92);
  color: #fff;
  border-radius: 12px;
  padding: 7px 10px 6px;
  white-space: nowrap;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.16);
}
.tip[hidden] { display: none; }
.tip b { display: block; font-size: 15px; font-weight: 620; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
.tip span { display: block; margin-top: 1px; color: rgba(255, 255, 255, 0.68); font-size: 12px; font-weight: 500; }
.empty { margin: 12px 16px 16px; color: var(--muted); font-size: 15px; }
footer { margin-top: 28px; color: var(--muted); font-size: 13px; text-align: center; }
@media (prefers-reduced-motion: reduce) {
  .halo { animation: none; }
}
@media (max-width: 520px) {
  main { padding: 28px 16px 48px; }
  h1 { font-size: 24px; }
  .group span, .group strong { font-size: 16px; }
  .tabs button { font-size: 12px; padding: 7px 2px; }
}
"""


def pm25_band(value: float) -> tuple[str, str]:
    for limit, name, color in BANDS:
        if value <= limit:
            return name, color
    return POOR


def ago(seconds: int) -> str:
    seconds = max(0, int(seconds))
    if seconds < 10:
        return 'just now'
    if seconds < 60:
        return f'{seconds} seconds ago'
    minutes = seconds // 60
    if minutes < 60:
        unit = 'minute' if minutes == 1 else 'minutes'
        return f'{minutes} {unit} ago'
    hours = minutes // 60
    if hours < 24:
        unit = 'hour' if hours == 1 else 'hours'
        return f'{hours} {unit} ago'
    days = hours // 24
    unit = 'day' if days == 1 else 'days'
    return f'{days} {unit} ago'


def format_pm(value) -> str:
    if value is None:
        return '—'
    return str(int(round(float(value))))


def format_percent(value) -> str:
    if value is None:
        return '—'
    return f'{int(round(float(value)))}%'


def format_temperature(value) -> str:
    if value is None:
        return '—'
    return f'{float(value):.1f} °C'


def format_days(value) -> str:
    if value is None:
        return '—'
    number = int(round(float(value)))
    unit = 'day' if number == 1 else 'days'
    return f'{number} {unit}'


def format_power(value) -> str:
    if value is None:
        return '—'
    return 'On' if int(value) else 'Off'


def format_mode(mode, favorite) -> str:
    if mode is None:
        return '—'
    names = {0: 'Auto', 1: 'Sleep', 2: 'Favorite'}
    try:
        number = int(mode)
    except (TypeError, ValueError):
        return '—'
    label = names.get(number, str(number))
    if number == 2 and favorite is not None:
        return f'{label} · {int(favorite)}'
    return label


def format_fault(value) -> str:
    if value is None:
        return '—'
    names = {0: 'None', 2: 'Motor stopped', 3: 'Sensor lost'}
    try:
        number = int(value)
    except (TypeError, ValueError):
        return '—'
    return names.get(number, str(number))


def format_rpm(value) -> str:
    return f'{int(value)} rpm'


def hourly_averages(points: list[tuple[int, float]], offset: int) -> list[tuple[int, float]]:
    buckets: dict[int, list[float]] = {}
    for ts, value in points:
        if not math.isfinite(value):
            continue
        bucket = ((int(ts) + offset) // 3600) * 3600 - offset
        buckets.setdefault(bucket, []).append(float(value))
    return [(bucket, sum(values) / len(values)) for bucket, values in sorted(buckets.items())]


def split_segments(points: list[tuple[int, float]], max_gap: int) -> list[list[tuple[int, float]]]:
    if not points:
        return []
    groups = [[points[0]]]
    for point in points[1:]:
        if point[0] - groups[-1][-1][0] > max_gap:
            groups.append([point])
        else:
            groups[-1].append(point)
    return groups


def local_offset(now: datetime | None = None) -> int:
    moment = now or datetime.now().astimezone()
    offset = moment.utcoffset()
    if offset is None:
        return 0
    return int(offset.total_seconds())


def scale_max(peak: float) -> float:
    target = max(peak, 60)
    if target <= 60:
        return 60
    if target <= 100:
        return float(math.ceil(target / 10) * 10)
    if target <= 200:
        return float(math.ceil(target / 20) * 20)
    return float(math.ceil(min(target, 600) / 50) * 50)


def y_domain(kind: str, values: list[float]) -> tuple[float, float]:
    lo = min(values)
    hi = max(values)
    if kind == 'pm25':
        return 0.0, scale_max(hi)
    if kind == 'humidity':
        return 0.0, 100.0
    if kind == 'motor_rpm':
        step = 100 if hi <= 1000 else 250 if hi <= 2500 else 500
        top = step if hi <= 0 else math.ceil(hi / step) * step
        return 0.0, float(max(top, step))
    span = hi - lo
    pad = 1.0 if span < 0.05 else max(span * 0.2, 0.4)
    return lo - pad, hi + pad


def format_axis(value: float, kind: str) -> str:
    if kind == 'temperature':
        return f'{value:.1f}'
    return str(int(round(value)))


METRICS = (
    {'id': 'pm25', 'label': 'PM2.5', 'unit': 'µg/m³', 'digits': 0, 'bands': True},
    {'id': 'temperature', 'label': 'Temperature', 'unit': '°C', 'digits': 1, 'color': '#FF9F0A'},
    {'id': 'humidity', 'label': 'Humidity', 'unit': '%', 'digits': 0, 'color': '#0A84FF'},
    {'id': 'motor_rpm', 'label': 'Motor', 'unit': 'rpm', 'digits': 0, 'color': '#5E5CE6'},
)


def format_tick(ts: int, span: int) -> str:
    moment = datetime.fromtimestamp(ts)
    if span <= 36 * 3600:
        return f'{moment:%H:%M}'
    return f'{moment.day} {MONTHS[moment.month - 1]}'


def chart_svg(points: list[tuple[int, float]], color: str, kind: str, label: str) -> str:
    finite = [(int(ts), float(value)) for ts, value in points if math.isfinite(value)]
    if not finite:
        return ''
    width = 720
    height = 210
    pad_l, pad_r, pad_t, pad_b = 46, 16, 14, 28
    xmin = finite[0][0]
    xmax = finite[-1][0]
    if xmax <= xmin:
        xmax = xmin + 1
    ymin, ymax = y_domain(kind, [value for _ts, value in finite])
    if ymax <= ymin:
        ymax = ymin + 1
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    def xmap(ts: float) -> float:
        return pad_l + (ts - xmin) / (xmax - xmin) * plot_w

    def ymap(value: float) -> float:
        return pad_t + (1 - (value - ymin) / (ymax - ymin)) * plot_h

    shapes = []
    if kind == 'pm25':
        for low, high, band_fill in ((0, 20, '#3DDC97'), (20, 35, '#F2D43D'), (35, 55, '#F59342'), (55, ymax, '#EF5350')):
            top = min(high, ymax)
            bottom = max(low, ymin)
            if top <= bottom:
                continue
            y = ymap(top)
            shapes.append(
                f'<rect x="{pad_l:.1f}" y="{y:.1f}" width="{plot_w:.1f}" height="{ymap(bottom) - y:.1f}" fill="{band_fill}" fill-opacity="0.14"/>'
            )
    font = '-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif'
    for tick in (ymax, (ymin + ymax) / 2, ymin):
        y = ymap(tick)
        shapes.append(
            f'<line x1="{pad_l:.1f}" y1="{y:.1f}" x2="{pad_l + plot_w:.1f}" y2="{y:.1f}" stroke="rgba(60,60,67,0.12)" stroke-width="1"/>'
        )
        shapes.append(
            f'<text x="{pad_l - 8:.1f}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="#aeaeb2" font-family="{font}">{escape(format_axis(tick, kind))}</text>'
        )
    baseline = ymap(ymin)
    coords = [(xmap(ts), ymap(value)) for ts, value in finite]
    if len(coords) == 1:
        x, y = coords[0]
        shapes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="{color}"/>')
    else:
        line = ' '.join(f'{x:.1f},{y:.1f}' for x, y in coords)
        polygon = f'{coords[0][0]:.1f},{baseline:.1f} {line} {coords[-1][0]:.1f},{baseline:.1f}'
        shapes.append(f'<polygon points="{polygon}" fill="{color}" fill-opacity="0.16"/>')
        shapes.append(
            f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
        )
    shapes.append(
        f'<rect class="hit" x="{pad_l:.1f}" y="{pad_t:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" fill="transparent"/>'
    )
    shapes.append(
        f'<g class="focus" visibility="hidden" pointer-events="none">'
        f'<line class="focus-line" stroke="{color}" stroke-opacity="0.35" stroke-width="1" y1="{pad_t:.1f}" y2="{pad_t + plot_h:.1f}"/>'
        f'<circle class="focus-dot" r="4.5" fill="{color}" stroke="#fff" stroke-width="2"/>'
        f'</g>'
    )
    span = xmax - xmin
    for ts, anchor in ((xmin, 'start'), ((xmin + xmax) // 2, 'middle'), (xmax, 'end')):
        shapes.append(
            f'<text x="{xmap(ts):.1f}" y="{height - 8}" text-anchor="{anchor}" font-size="11" fill="#aeaeb2" font-family="{font}">{escape(format_tick(int(ts), span))}</text>'
        )
    caption = f'{label} from {format_tick(xmin, span)} to {format_tick(xmax, span)}'
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{escape(caption)}" '
        f'data-xmin="{xmin}" data-xmax="{xmax}" data-pad-l="{pad_l}" data-pad-t="{pad_t}" '
        f'data-plot-w="{plot_w:.1f}" data-plot-h="{plot_h:.1f}" data-ymin="{ymin}" data-ymax="{ymax}">'
        f'{"".join(shapes)}</svg>'
    )


def build_page(db, *, now: int, poll_seconds: int, heartbeat_warning: str | None = None, offset: int | None = None) -> str:
    if offset is None:
        offset = local_offset()
    latest = db.latest()
    month_start = now - 30 * 24 * 3600
    week_start = now - 7 * 24 * 3600
    day_start = now - 24 * 3600
    history = {}
    for metric in METRICS:
        points = db.series_since(metric['id'], month_start)
        history[metric['id']] = {
            'day': [point for point in points if point[0] >= day_start],
            'week': hourly_averages([point for point in points if point[0] >= week_start], offset),
            'month': hourly_averages(points, offset),
        }
    show_rpm = latest is not None and latest.get('motor_rpm') is not None and db.motor_rpm_varies()
    return render_page(
        latest,
        history,
        now=now,
        poll_seconds=poll_seconds,
        heartbeat_warning=heartbeat_warning,
        show_rpm=show_rpm,
    )


def render_page(latest, history, *, now: int, poll_seconds: int, heartbeat_warning: str | None, show_rpm: bool) -> str:
    if latest is None:
        age_text = 'No readings yet'
        unreachable = False
        pm = None
    else:
        age = max(0, int(now) - int(latest['ts']))
        age_text = ago(age)
        unreachable = age > 2 * poll_seconds
        pm = latest.get('pm25')

    if pm is None:
        band_name = ''
        band_color = QUIET
        number = '—'
    else:
        band_name, band_color = pm25_band(float(pm))
        number = format_pm(pm)

    title = 'Mote' if pm is None else f'Mote · {number} {band_name}'
    banners = []
    if latest is None:
        banners.append('<p class="banner down">Waiting for the first reading from the purifier.</p>')
    elif unreachable:
        banners.append(f'<p class="banner down">The purifier is unreachable. Last reading {escape(age_text)}.</p>')
    if heartbeat_warning:
        banners.append(f'<p class="banner warn">{escape(heartbeat_warning)}</p>')

    source = latest or {}
    fault = source.get('fault')
    stats = [
        ('Humidity', format_percent(source.get('humidity')), ''),
        ('Temperature', format_temperature(source.get('temperature')), ''),
        ('Mode', format_mode(source.get('mode'), source.get('favorite_level')), ''),
        ('Power', format_power(source.get('power')), ''),
        ('Filter life', format_percent(source.get('filter_life')), ''),
        ('Filter left', format_days(source.get('filter_days_left')), ''),
        ('Fault', format_fault(fault), 'bad' if fault not in (None, 0) else ''),
    ]
    if show_rpm:
        stats.append(('Motor', format_rpm(source.get('motor_rpm')), ''))
    stat_html = ''.join(
        f'<div class="row {extra}"><span>{escape(label)}</span><strong>{escape(value)}</strong></div>'
        for label, value, extra in stats
    )
    tabs = ''.join(
        f'<button type="button" role="tab" data-tab="{metric["id"]}">{escape(metric["label"])}</button>' for metric in METRICS
    )
    blocks = []
    for metric in METRICS:
        color = band_color if metric['id'] == 'pm25' else metric['color']
        window = history[metric['id']]
        body = (
            chart_section('24 hours', '', window['day'], color, metric)
            + chart_section('7 days', 'hourly average', window['week'], color, metric)
            + chart_section('30 days', 'hourly average', window['month'], color, metric)
        )
        blocks.append(f'<div class="series series-{metric["id"]}">{body}</div>')
    charts = f'<div class="history"><div class="tabs" role="tablist" aria-label="Chart metric">{tabs}</div>{"".join(blocks)}</div>'
    stale = ' stale' if unreachable else ''
    band_html = f'<span class="band-name">{escape(band_name)}</span>' if band_name else ''
    every_poll = _every(poll_seconds)
    footer = f'Reads the purifier {every_poll}. This page refreshes every {PAGE_REFRESH_SECONDS} seconds.'
    return (
        '<!DOCTYPE html>\n'
        '<html lang="en">\n'
        '<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta http-equiv="refresh" content="{PAGE_REFRESH_SECONDS}">\n'
        f'<meta name="theme-color" content="{band_color}">\n'
        f'<title>{escape(title)}</title>\n'
        f'<style>\n{CSS}</style>\n'
        '<script>\n'
        'try {\n'
        "  var saved = localStorage.getItem('mote-series');\n"
        "  if (saved === 'pm25' || saved === 'temperature' || saved === 'humidity' || saved === 'motor_rpm')\n"
        '    document.documentElement.dataset.series = saved;\n'
        '} catch (e) {}\n'
        '</script>\n'
        '</head>\n'
        f'<body style="--band: {band_color}">\n'
        '<main>\n'
        '<header><h1>Mote</h1>'
        f'<p class="age">{escape(age_text)}</p></header>\n'
        f'{"".join(banners)}\n'
        f'<div class="orb-wrap"><div class="halo"></div><div class="orb{stale}"><b>{escape(number)}</b><span class="unit">µg/m³</span>{band_html}</div></div>\n'
        f'<section class="group" aria-label="Readings">{stat_html}</section>\n'
        f'{charts}\n'
        f'<footer>{escape(footer)}</footer>\n'
        '</main>\n'
        f'<script>\n{CHART_SCRIPT}</script>\n'
        '</body>\n'
        '</html>\n'
    )


def chart_section(title: str, note: str, points, color: str, metric: dict) -> str:
    note_html = f' <small>{escape(note)}</small>' if note else ''
    if not points:
        body = f'<p class="empty">No {escape(metric["label"])} in this range yet.</p>'
        return f'<section class="chart"><h2>{escape(title)}{note_html}</h2><div class="chart-card">{body}</div></section>'
    svg = chart_svg(points, color, metric['id'], metric['label'])
    payload = json.dumps([[int(ts), round(float(value), 2)] for ts, value in points], separators=(',', ':'))
    note_attr = escape(note, quote=True)
    return (
        f'<section class="chart"><h2>{escape(title)}{note_html}</h2>'
        f'<div class="chart-card" data-unit="{escape(metric["unit"], quote=True)}" data-digits="{metric["digits"]}" data-note="{note_attr}">'
        f'{svg}'
        f'<div class="tip" hidden><b></b><span></span></div>'
        f'<script type="application/json" class="points">{payload}</script>'
        f'</div></section>'
    )


CHART_SCRIPT = """
(function () {
  var key = 'mote-series';
  var root = document.documentElement;
  var tabs = document.querySelectorAll('[data-tab]');
  function select(id) {
    root.dataset.series = id;
    tabs.forEach(function (tab) {
      tab.setAttribute('aria-selected', tab.getAttribute('data-tab') === id ? 'true' : 'false');
    });
    try { localStorage.setItem(key, id); } catch (e) {}
  }
  var current = root.dataset.series || 'pm25';
  if (!document.querySelector('[data-tab="' + current + '"]')) current = 'pm25';
  select(current);
  tabs.forEach(function (tab) {
    tab.addEventListener('click', function () { select(tab.getAttribute('data-tab')); });
  });

  var months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function pad(number) { return (number < 10 ? '0' : '') + number; }
  function formatWhen(ts) {
    var date = new Date(ts * 1000);
    return date.getDate() + ' ' + months[date.getMonth()] + ', ' + pad(date.getHours()) + ':' + pad(date.getMinutes());
  }
  function formatValue(value, digits, unit) {
    var text = digits > 0 ? value.toFixed(digits) : String(Math.round(value));
    return unit === '%' ? text + unit : text + ' ' + unit;
  }
  function nearest(points, ts) {
    var best = 0;
    var bestDist = Math.abs(points[0][0] - ts);
    for (var i = 1; i < points.length; i++) {
      var dist = Math.abs(points[i][0] - ts);
      if (dist < bestDist) { best = i; bestDist = dist; }
    }
    return points[best];
  }

  document.querySelectorAll('.chart-card').forEach(function (card) {
    var svg = card.querySelector('svg');
    var raw = card.querySelector('.points');
    var tip = card.querySelector('.tip');
    var focus = card.querySelector('.focus');
    if (!svg || !raw || !tip || !focus) return;
    var points = JSON.parse(raw.textContent);
    if (!points.length) return;
    var line = focus.querySelector('.focus-line');
    var dot = focus.querySelector('.focus-dot');
    var value = tip.querySelector('b');
    var when = tip.querySelector('span');
    var xmin = Number(svg.dataset.xmin);
    var xmax = Number(svg.dataset.xmax);
    var ymin = Number(svg.dataset.ymin);
    var ymax = Number(svg.dataset.ymax);
    var padL = Number(svg.dataset.padL);
    var padT = Number(svg.dataset.padT);
    var plotW = Number(svg.dataset.plotW);
    var plotH = Number(svg.dataset.plotH);
    var digits = Number(card.dataset.digits || 0);
    var unit = card.dataset.unit || '';
    var note = card.dataset.note || '';

    function hide() {
      tip.hidden = true;
      focus.setAttribute('visibility', 'hidden');
    }
    function show(event) {
      var mapped = svg.createSVGPoint();
      mapped.x = event.clientX;
      mapped.y = event.clientY;
      var ctm = svg.getScreenCTM();
      if (!ctm) return;
      var local = mapped.matrixTransform(ctm.inverse());
      if (local.x < padL || local.x > padL + plotW || local.y < padT || local.y > padT + plotH) {
        hide();
        return;
      }
      var ts = xmin + (local.x - padL) / plotW * (xmax - xmin);
      var point = nearest(points, ts);
      var x = padL + (point[0] - xmin) / (xmax - xmin) * plotW;
      var y = padT + (1 - (point[1] - ymin) / (ymax - ymin)) * plotH;
      line.setAttribute('x1', x);
      line.setAttribute('x2', x);
      dot.setAttribute('cx', x);
      dot.setAttribute('cy', y);
      focus.setAttribute('visibility', 'visible');
      value.textContent = formatValue(point[1], digits, unit);
      when.textContent = formatWhen(point[0]) + (note ? ' · ' + note : '');
      tip.hidden = false;
      var bounds = card.getBoundingClientRect();
      var at = svg.createSVGPoint();
      at.x = x;
      at.y = y;
      var placed = at.matrixTransform(ctm);
      var left = placed.x - bounds.left;
      var width = tip.offsetWidth;
      left = Math.max(width / 2 + 8, Math.min(bounds.width - width / 2 - 8, left));
      tip.style.left = left + 'px';
      tip.style.top = (placed.y - bounds.top) + 'px';
    }
    svg.addEventListener('pointermove', show);
    svg.addEventListener('pointerdown', show);
    svg.addEventListener('pointerleave', hide);
  });
})();
"""


def _every(seconds: int) -> str:
    unit = 'second' if seconds == 1 else 'seconds'
    return f'every {seconds} {unit}'
