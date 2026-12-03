"""Exercise the real game route and WebGL using explicit HTTP/WS snapshot fixtures."""

import json
from itertools import product
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run():
    base = os.environ.get("LAYOUT_BASE_URL", "http://127.0.0.1:5199")
    out = Path(
        os.environ.get(
            "STARLINE_RESULTS",
            Path(__file__).resolve().parents[1] / "test-results" / "starline-3d",
        )
    )
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel=None
            if os.environ.get("CHROMIUM_PATH") or os.environ.get("CI")
            else "msedge",
            executable_path=os.environ.get("CHROMIUM_PATH"),
            args=[]
            if os.environ.get("STARLINE_NATIVE_GL") == "1"
            else [
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ],
        )
        results = []
        for role, device in (("a", "echo_gate"), ("b", "power_panel")):
            page = browser.new_page(
                reduced_motion="reduce",
                viewport={"width": 1280, "height": 800},
                has_touch=True,
            )
            page.add_init_script("""(() => {
              if (location.search.includes('slow-render=1')) {
                const raf = window.requestAnimationFrame;
                let simulated = performance.now();
                window.requestAnimationFrame = callback => raf.call(window, () => callback(simulated += 250));
              }
              // Time the browser callback only when it submits an actual scene draw.
              // This includes JavaScript and synchronous driver submission, not GPU execution.
              let sceneDraws = 0;
              for (const name of ['drawElements', 'drawArrays']) {
                const draw = WebGL2RenderingContext.prototype[name];
                WebGL2RenderingContext.prototype[name] = function(...args) {
                  if (this.canvas.dataset?.quality) sceneDraws++;
                  return draw.apply(this, args);
                };
              }
              const measuredRaf = window.requestAnimationFrame;
              window.requestAnimationFrame = callback => measuredRaf.call(window, time => {
                const samples = window.starlineCpuSamples;
                if (!samples) return callback(time);
                const before = sceneDraws, start = performance.now();
                try { callback(time); }
                finally {
                  if (sceneDraws > before) samples.push(performance.now() - start);
                }
              });
              window.starlineDrawCount = () => sceneDraws;
              window.starlineInteractive = null;
              const observer = new MutationObserver(() => {
                const button = document.querySelector('.stage button[data-device]');
                if (!button || button.disabled || !button.getClientRects().length) return;
                window.starlineInteractive = performance.now();
                observer.disconnect();
              });
              observer.observe(document, {subtree:true,childList:true,attributes:true});
            })()""")
            downloads = []
            page.on(
                "response",
                lambda res: (
                    downloads.append((res.url, res.status))
                    if res.url.split("?")[0].endswith(".glb")
                    and "?import" not in res.url
                    else None
                ),
            )
            page.goto(base)
            fixture = page.evaluate("""async () => ({
                me: (await import('/tests/fixtures.ts')).me,
                save: (await import('/tests/resource-fixtures.ts')).snapshot
            })""")
            save = fixture["save"]
            save.update(
                role=role,
                script_id="starline",
                script_version="1.2.0",
                scene_id="survey",
            )
            save["personal"]["devices"] = {device: {}}
            if role == "a":
                save["personal"]["devices"]["platform"] = {}
            page.route("**/api/me", lambda route: route.fulfill(json=fixture["me"]))
            page.route("**/api/saves/save_one", lambda route: route.fulfill(json=save))
            sockets = []

            def seed_socket(ws):
                sockets.append(ws)
                ws.send(json.dumps({"type": "snapshot", "save": save}))

            page.route_web_socket("**/api/ws/saves/*", seed_socket)
            url = base + "/saves/save_one"
            page.goto(url)
            expect(page.locator("#game-scene")).to_be_visible()
            expect(page.locator("canvas")).to_have_count(0)
            assert not downloads
            page.goto(url + "?preview=3d")
            canvas = page.locator("canvas")
            expect(canvas).to_be_visible()
            assert canvas.evaluate(
                "c => c.getContext('webgl2') !== null && c.width > 0"
            )
            hotspot = page.get_by_role(
                "button", name="查看回声闸" if role == "a" else "查看能源面板"
            )
            expect(hotspot).to_be_visible()
            assert downloads and all(
                f"survey_{role}.glb" in path and status == 200
                for path, status in downloads
            )
            foreign = "power_panel" if role == "a" else "echo_gate"
            expect(page.locator(f".stage [data-device='{foreign}']")).to_have_count(0)
            full_matrix = os.environ.get("STARLINE_FULL_MATRIX") == "1"
            tiers = {
                "a": ("pc-high", "mobile-low"),
                "b": ("pc-standard", "mobile-standard"),
            }[role]
            if full_matrix:
                tiers = ("pc-high", "pc-standard", "mobile-standard", "mobile-low")
            cdp = page.context.new_cdp_session(page)
            cases = (
                product(tiers, (False, True))
                if os.environ.get("STARLINE_ALL_ORIENTATIONS") == "1"
                else ((quality, quality.startswith("mobile")) for quality in tiers)
            )
            for quality, mobile in cases:
                label, width, height = (
                    ("portrait", 390, 844) if mobile else ("desktop", 1280, 800)
                )
                page.set_viewport_size({"width": width, "height": height})
                if full_matrix:
                    cdp.send(
                        "Emulation.setDeviceMetricsOverride",
                        {
                            "width": width,
                            "height": height,
                            "deviceScaleFactor": 2,
                            "mobile": mobile,
                        },
                    )
                page.goto(url + f"?preview=3d&quality={quality}")
                expect(hotspot).to_be_visible()
                assert hotspot.evaluate(
                    "(element) => element.offsetWidth >= 44 && element.offsetHeight >= 44"
                )
                interactive = round(page.evaluate("window.starlineInteractive"))
                expect(canvas).to_have_attribute("data-quality", quality)
                adapter = canvas.evaluate("""c => {
                  const gl = c.getContext('webgl2'), info = gl.getExtension('WEBGL_debug_renderer_info');
                  return gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
                }""")
                page.emulate_media(reduced_motion="no-preference")
                stage = page.locator(".stage")
                stage.scroll_into_view_if_needed()
                tag = f"{role}-{label}-{quality}" if full_matrix else f"{role}-{label}"
                stage.screenshot(path=out / f"{tag}.png")
                bounds, mark = stage.bounding_box(), hotspot.bounding_box()
                assert (
                    bounds
                    and mark
                    and all(
                        bounds[k]
                        <= mark[k]
                        <= bounds[k] + bounds[size] - mark[size] + 1
                        for k, size in (("x", "width"), ("y", "height"))
                    )
                )
                if role == "a":
                    switch = page.get_by_role("button", name="查看站台道岔")
                    if label == "portrait":
                        switch.tap()
                    else:
                        switch.click()
                    expect(page.locator("#device-platform")).to_be_focused()
                    stage.scroll_into_view_if_needed()
                    lever = switch.bounding_box()
                    bounds = stage.bounding_box()
                    assert bounds and lever
                    for k, size in (("x", "width"), ("y", "height")):
                        assert (
                            bounds[k]
                            <= lever[k]
                            <= bounds[k] + bounds[size] - lever[size] + 1
                        )
                heap_before = cdp.send("Runtime.getHeapUsage")["usedSize"]
                metrics = canvas.evaluate(
                    """(canvas, seconds) => new Promise(resolve => {
                  const gl=canvas.getContext('webgl2'), times=[], calls=[], refresh=[];
                  const cpu=[];
                  window.starlineCpuSamples=cpu;
                  const tiers={};
                  let count=0, peakTriangles=0, peakCalls=0, lastDraw, lastRefresh, losses=0;
                  const loss=()=>losses++;
                  canvas.addEventListener('webglcontextlost', loss);
                  const draw=gl.drawElements;
                  gl.drawElements=function(...args){
                    count++;
                    return draw.apply(this,args)
                  };
                  let previousTier=canvas.dataset.quality, downgrades=0, upgrades=0;
                  const order=['static','mobile-low','mobile-standard','pc-standard','pc-high'];
                  const start=performance.now();
                  function sample(t){
                    if (lastRefresh!==undefined) refresh.push(t-lastRefresh);
                    lastRefresh=t;
                    if(count>0){
                      if(lastDraw!==undefined) times.push(t-lastDraw);
                      lastDraw=t;calls.push(count);
                    }
                    peakTriangles=Math.max(peakTriangles,Number(canvas.dataset.triangles));
                    peakCalls=Math.max(peakCalls,Number(canvas.dataset.drawCalls));
                    count=0;
                    tiers[canvas.dataset.quality] = (tiers[canvas.dataset.quality] ?? 0) + 1;
                    if (canvas.dataset.quality !== previousTier) {
                      if (order.indexOf(canvas.dataset.quality) < order.indexOf(previousTier))
                        downgrades++;
                      else upgrades++;
                      previousTier=canvas.dataset.quality;
                    }
                    if(t-start<seconds*1000) return requestAnimationFrame(sample);
                    gl.drawElements=draw;canvas.removeEventListener('webglcontextlost',loss);
                    delete window.starlineCpuSamples;
                    times.sort((a,b)=>a-b);
                    refresh.sort((a,b)=>a-b);
                    cpu.sort((a,b)=>a-b);
                    const percentile=(values, p)=>values[Math.ceil(values.length*p)-1] ?? null;
                    const elapsed=t-start;
                    resolve({frames:calls.length,elapsed_ms:elapsed,mean_fps:calls.length*1000/elapsed,
                        effective_dpr:canvas.width/canvas.clientWidth,
                        p50_ms:percentile(times,.5),p95_ms:percentile(times,.95),p99_ms:percentile(times,.99),
                        raf_p95_ms:percentile(refresh,.95),
                        cpu_samples:cpu.length,cpu_p50_ms:percentile(cpu,.5),
                        cpu_p95_ms:percentile(cpu,.95),cpu_p99_ms:percentile(cpu,.99),
                        gpu_ms:null,downgrades,upgrades,
                        peak_draw_calls:peakCalls,peak_triangles:peakTriangles,
                        losses,tiers,final_quality:canvas.dataset.quality});
                  }
                  requestAnimationFrame(sample)
                })""",
                    int(os.environ.get("SAMPLE_SECONDS", "3")),
                )
                assert metrics["peak_draw_calls"] > 0 and metrics["losses"] == 0
                assert metrics["frames"] > 0 and metrics["cpu_samples"] > 0, metrics
                assert metrics["peak_draw_calls"] <= 30, metrics
                assert 0 < metrics["peak_triangles"] <= 30_000, metrics
                results.append(
                    dict(
                        role=role,
                        viewport=label,
                        initial_quality=quality,
                        browser=browser.version,
                        adapter=adapter,
                        interactive_ms=interactive,
                        js_heap_delta_bytes=cdp.send("Runtime.getHeapUsage")["usedSize"]
                        - heap_before,
                        **metrics,
                    )
                )
                print(results[-1], flush=True)
                page.emulate_media(reduced_motion="reduce")

            page.get_by_role(
                "button", name="查看回声闸" if role == "a" else "查看能源面板"
            ).click()
            expect(page.locator("#device-" + device)).to_be_focused()
            page.get_by_role("button", name="播放轨道镜头样片").click()
            page.wait_for_function("document.querySelector('video').currentTime > 0")
            page.get_by_role("button", name="跳过样片").click()
            expect(page.locator("video")).to_be_hidden()
            if role == "a":
                page.goto(url + "?preview=3d&quality=mobile-low&slow-render=1")
                expect(hotspot).to_be_visible()
                page.emulate_media(reduced_motion="no-preference")
                expect(canvas).to_have_attribute(
                    "data-quality", "static", timeout=15000
                )
                hotspot.click()
                expect(page.locator("#device-echo_gate")).to_be_focused()
                before = canvas.screenshot()
                save["version"] = 8
                save["presentation"]["visual_state"] = [
                    {"id": "gate_position", "value": "east"},
                    {"id": "rail_connected", "value": True},
                ]
                sockets[-1].send(json.dumps({"type": "snapshot", "save": save}))
                expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-version", "8"
                )
                expect(canvas).to_have_attribute("data-quality", "static")
                assert before != canvas.screenshot()
                page.emulate_media(reduced_motion="reduce")
                save["presentation"]["visual_state"] = []
                page.goto(url + "?preview=3d")
            expect(hotspot).to_be_visible()
            original = canvas.screenshot()
            save["version"] = 9
            save["presentation"]["visual_state"] = [
                {"id": "gate_position", "value": "east"}
                if role == "a"
                else {"id": "echo_available", "value": True},
                {"id": "rail_connected", "value": True},
            ]
            page.reload()
            expect(hotspot).to_be_visible()
            assert original != canvas.screenshot()
            save.update(scene_id="boarding", version=10)
            save["presentation"]["visual_state"] = [
                {"id": "rail_connected", "value": True}
            ]
            page.reload()
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-scene", "boarding"
            )
            expect(hotspot).to_be_visible()
            canvas.evaluate(
                "c => c.getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()"
            )
            page.get_by_role("button", name="重试三维画面").click()
            expect(hotspot).to_be_visible()
            expect(page.locator("#game-scene")).to_be_visible()
            page.route(f"**/survey_{role}.glb", lambda route: route.abort())
            page.reload()
            expect(page.get_by_role("button", name="重试三维画面")).to_be_visible()
            expect(page.locator("#game-scene")).to_be_visible()
            page.unroute(f"**/survey_{role}.glb")
            page.get_by_role("button", name="重试三维画面").click()
            expect(hotspot).to_be_visible()
            canvas.evaluate("""c => {
              window.starlinePreviousContext = c.getContext('webgl2');
              Object.defineProperty(document, 'hidden', {configurable: true, value: true});
              document.dispatchEvent(new Event('visibilitychange'));
              window.starlineHiddenDraws = window.starlineDrawCount();
            }""")
            page.emulate_media(reduced_motion="no-preference")
            assert page.evaluate("""async () => {
              for (let i=0; i<8; i++) await new Promise(requestAnimationFrame);
              return window.starlineDrawCount() === window.starlineHiddenDraws;
            }""")
            canvas.evaluate("""c => {
              delete document.hidden;
              document.dispatchEvent(new Event('visibilitychange'));
              if (window.starlinePreviousContext !== c.getContext('webgl2'))
                throw new Error('Context replaced on visibility change');
              delete window.starlinePreviousContext;
            }""")
            page.wait_for_function(
                "window.starlineDrawCount() > window.starlineHiddenDraws"
            )
            page.emulate_media(reduced_motion="reduce")
            previous = canvas.element_handle()
            assert previous
            previous.evaluate(
                "c => { window.starlineOldContext = c.getContext('webgl2') }"
            )
            other = {**save, "id": "save_other", "version": 12}
            page.route(
                "**/api/saves/save_other", lambda route: route.fulfill(json=other)
            )
            page.route_web_socket(
                "**/api/ws/saves/save_other",
                lambda ws: ws.send(json.dumps({"type": "snapshot", "save": other})),
            )
            page.locator("#app").evaluate(
                "(el) => el.__vue_app__.config.globalProperties.$router.push('/saves/save_other?preview=3d')"
            )
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-version", "12"
            )
            expect(hotspot).to_be_visible()
            page.wait_for_function(
                "c => !c.isConnected && window.starlineOldContext.isContextLost()",
                arg=previous,
                polling=100,
            )
            page.evaluate("delete window.starlineOldContext")
            previous.dispose()
            previous = canvas.element_handle()
            assert previous
            page.locator('[data-test="save-entry"] a').click()
            expect(canvas).to_have_count(0)
            page.wait_for_function(
                "c => c.getContext('webgl2').isContextLost()", arg=previous, polling=100
            )
            previous.dispose()
            page.close()
        (out / "metrics.json").write_text(json.dumps(results, indent=2) + "\n")
        print(
            "Passed: Chromium",
            browser.version,
            "WebGL2, both roles, hotspot, clip, reload, context recovery",
        )
        browser.close()


if __name__ == "__main__":
    run()
