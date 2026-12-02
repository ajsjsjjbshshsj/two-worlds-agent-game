"""Opt-in Windows/Chromium sampling of actual gameplay. Export only aggregate measurements."""

from collections import Counter
import json
from math import ceil
from pathlib import Path
from urllib.parse import urlsplit

PROFILES = {
    "pc-high": (1440, 900, 2),
    "pc-standard": (1280, 800, 1.5),
    "mobile-standard": (430, 932, 1.25),
    "mobile-low": (375, 667, 1),
}

OBSERVE = """(() => {
  let previous, bins = {}, draws = 0, elapsed = 0, first = null, decodeErrors = 0;
  let active = true;
  let lastReport = 0;
  function report() {
    window.recordMediaSample(JSON.stringify({doc: performance.timeOrigin, bins, draws, elapsed, first, decodeErrors}));
    bins = {}; draws = 0; elapsed = 0; decodeErrors = 0;
  }
  function frame(t) {
    if (!document.hidden && previous !== undefined && t > previous) {
      const ms = t - previous, key = Math.round(ms * 10);
      bins[key] = (bins[key] || 0) + 1; draws++; elapsed += ms;
    }
    previous = document.hidden ? undefined : t;
    if (first === null && document.querySelector('form[data-kind] button:enabled')) first = t;
    if (t - lastReport >= 1000) { report(); lastReport = t; }
    if (active) requestAnimationFrame(frame);
  }
  document.addEventListener('visibilitychange', () => { previous = undefined });
  document.addEventListener('error', e => {
    if (e.target instanceof HTMLVideoElement && e.target.error?.code === 3) decodeErrors++;
  }, true);
  window.flushMediaSample = () => {
    if (!active) return;
    active = false;
    report();
  };
  window.addEventListener('pagehide', e => {
    if (e.isTrusted) window.flushMediaSample();
  });
  requestAnimationFrame(frame);
})();"""


class MediaSample:
    def __init__(self, page):
        self.page = page
        self.docs = []
        self.video_requests = set()
        self.video_bytes = 0
        self.http_failures = 0
        cdp = self.cdp = page.context.new_cdp_session(page)
        self.start_heap = cdp.send("Runtime.getHeapUsage")["usedSize"]
        cdp.on("Network.responseReceived", self.response)
        cdp.on("Network.loadingFinished", self.finished)
        cdp.on("Network.loadingFailed", self.failed)
        cdp.send("Network.enable")
        cdp.on("Runtime.bindingCalled", self.record)
        cdp.send("Runtime.enable")
        cdp.send("Runtime.addBinding", {"name": "recordMediaSample"})
        page.add_init_script(OBSERVE)

    def record(self, event):
        if event["name"] == "recordMediaSample":
            self.docs.append(json.loads(event["payload"]))

    def response(self, event):
        if urlsplit(event["response"]["url"]).path.endswith(".webm") and event[
            "response"
        ]["mimeType"].startswith("video/"):
            self.video_requests.add(event["requestId"])

    def finished(self, event):
        if event["requestId"] in self.video_requests:
            self.video_requests.remove(event["requestId"])
            self.video_bytes += event["encodedDataLength"]

    def failed(self, event):
        if event["requestId"] in self.video_requests:
            self.video_requests.remove(event["requestId"])
            self.http_failures += 1

    def write(self, output, story, profile, role, browser):
        self.page.evaluate("window.flushMediaSample()")
        bins = Counter()
        for doc in self.docs:
            bins.update({int(k): v for k, v in doc["bins"].items()})
        count = sum(bins.values())
        assert count > 0
        remaining = ceil(count * 0.95)
        for interval in sorted(bins):
            remaining -= bins[interval]
            if remaining <= 0:
                break
        timings = [d["first"] for d in self.docs if d["first"] is not None]
        result = dict(
            script=story,
            role=role,
            viewport_profile=profile,
            browser=browser,
            documents=len({d["doc"] for d in self.docs}),
            first_action_ms=timings[0] if timings else None,
            raf_p95_ms=interval / 10,
            mean_raf_fps=1000 * count / sum(d["elapsed"] for d in self.docs),
            js_heap_delta_bytes=self.cdp.send("Runtime.getHeapUsage")["usedSize"]
            - self.start_heap,
            video_transfer_bytes=self.video_bytes,
            failed_after_response=self.http_failures,
            decode_errors=sum(d["decodeErrors"] for d in self.docs),
        )
        with Path(output).open("a", encoding="utf-8") as file:
            file.write(json.dumps(result) + "\n")
