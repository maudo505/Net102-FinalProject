// 3D management topology. Uses three.js (loaded in topology.html).
// Live status comes from the existing Flask route /api/devices/status.
(function () {
    var box = document.getElementById("scene");
    if (!box) { return; }
    if (typeof THREE === "undefined") {
        box.textContent = "The 3D library did not load. This page needs internet access to cdnjs.cloudflare.com.";
        return;
    }

    // ---------- lab description (matches your EVE-NG diagram) ----------
    var NODES = {
        host:  { kind: "host",   title: "Automation Host",   sub: "192.168.56.1 (pnet0)", pos: [0, 0, -7] },
        cloud: { kind: "cloud",  title: "Management Cloud0", sub: "192.168.56.0/24",      pos: [0, 0.8, -2.2] },
        R1:    { kind: "router", title: "R1", model: "Cisco 7206VXR", role: "Router", iface: "e1/0", pos: [-6.5, 0, 4.5] },
        R2:    { kind: "router", title: "R2", model: "Cisco 7206VXR", role: "Router", iface: "e1/0", pos: [0, 0, 1] },
        SW1:   { kind: "switch", title: "SW1", model: "Layer 2/3 switch", role: "Switch", iface: "e0/0", pos: [6.5, 0, 4.5] }
    };
    // a, b = node keys; la/lb = interface label at each end; mid = text in the middle
    var LINKS = [
        { a: "host",  b: "cloud", la: "",      lb: "pnet0", mid: "HTTP / SSH" },
        { a: "cloud", b: "R1",    la: "pnet0", lb: "e1/0",  mid: "Management SSH" },
        { a: "cloud", b: "R2",    la: "pnet0", lb: "e1/0",  mid: "Management SSH" },
        { a: "cloud", b: "SW1",   la: "pnet0", lb: "e0/0",  mid: "Management SSH" },
        // data links between the devices (data: true)
        { a: "R1",    b: "R2",    la: "e1/1",  lb: "e1/1",  mid: "Data link", data: true },
        { a: "R1",    b: "SW1",   la: "e1/2",  lb: "e0/1",  mid: "Data link", data: true }
    ];

    var COLOR = { online: 0x2d8a57, offline: 0xc0392b, unknown: 0x8a8a8a, data: 0x2f6fb3 };
    var status = {};          // name -> true / false (undefined = not checked yet)
    var details = {};         // name -> { host, port, last_checked }

    // ---------- scene, camera, renderer ----------
    var scene = new THREE.Scene();
    scene.background = new THREE.Color(0xe4e4e4);
    var camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
    var renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    box.appendChild(renderer.domElement);

    scene.add(new THREE.AmbientLight(0xffffff, 0.75));
    var sun = new THREE.DirectionalLight(0xffffff, 0.6);
    sun.position.set(6, 12, 8);
    scene.add(sun);
    scene.add(new THREE.GridHelper(24, 24, 0x999999, 0xc8c8c8));
    var selRing = new THREE.Mesh(new THREE.TorusGeometry(2.0, 0.05, 8, 48), new THREE.MeshBasicMaterial({ color: 0x000000 }));
    selRing.rotation.x = Math.PI / 2; selRing.visible = false;
    scene.add(selRing);

    // ---------- helpers ----------
    function mat(color) { return new THREE.MeshStandardMaterial({ color: color, roughness: 0.55, metalness: 0.1 }); }

    function makeLabel(line1, line2, w, h, scaleX, scaleY) {
        var c = document.createElement("canvas");
        c.width = w; c.height = h;
        var g = c.getContext("2d");
        g.fillStyle = "#ffffff"; g.strokeStyle = "#000000"; g.lineWidth = 4;
        g.fillRect(2, 2, w - 4, h - 4); g.strokeRect(2, 2, w - 4, h - 4);
        g.fillStyle = "#000000"; g.textAlign = "center"; g.textBaseline = "middle";
        if (line2) {
            g.font = "bold " + Math.round(h * 0.34) + "px Arial"; g.fillText(line1, w / 2, h * 0.34);
            g.font = Math.round(h * 0.27) + "px Arial";           g.fillText(line2, w / 2, h * 0.72);
        } else {
            g.font = "bold " + Math.round(h * 0.5) + "px Arial";  g.fillText(line1, w / 2, h / 2);
        }
        var tex = new THREE.CanvasTexture(c);
        var sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false }));
        sprite.scale.set(scaleX, scaleY, 1);
        sprite.renderOrder = 10;
        return sprite;
    }

    function vec(p) { return new THREE.Vector3(p[0], p[1], p[2]); }

    // ---------- build nodes ----------
    var nodeGroups = {};
    Object.keys(NODES).forEach(function (key) {
        var n = NODES[key];
        var g = new THREE.Group();
        g.position.copy(vec(n.pos));
        g.userData.key = key;

        var disc = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 1.7, 0.06, 40), mat(COLOR.unknown));
        disc.position.y = 0.03 - n.pos[1];
        g.add(disc);
        g.userData.disc = disc;

        var body;
        if (n.kind === "router") {
            body = new THREE.Mesh(new THREE.CylinderGeometry(1.0, 1.0, 0.55, 36), mat(0x3b6ea5));
            body.position.y = 0.33;
            var ring = new THREE.Mesh(new THREE.TorusGeometry(0.62, 0.07, 12, 36), mat(0xffffff));
            ring.rotation.x = Math.PI / 2; ring.position.y = 0.63;
            g.add(ring);
        } else if (n.kind === "switch") {
            body = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.5, 1.3), mat(0x4a7f9e));
            body.position.y = 0.31;
            for (var i = 0; i < 6; i++) {
                var port = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.12, 0.05), mat(0xffffff));
                port.position.set(-0.9 + i * 0.36, 0.34, 0.67);
                g.add(port);
            }
        } else if (n.kind === "host") {
            body = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.2, 1.3), mat(0x555555));
            body.position.y = 0.13;
            var screen = new THREE.Mesh(new THREE.BoxGeometry(2.0, 1.2, 0.1), mat(0x222222));
            screen.position.set(0, 0.85, -0.4); screen.rotation.x = -0.12;
            g.add(screen);
        } else { // cloud
            body = new THREE.Group();
            [[0, 0, 0, 0.9], [-0.9, -0.1, 0.1, 0.65], [0.9, -0.1, 0, 0.7], [0.35, 0.35, 0.1, 0.6], [-0.4, 0.3, -0.1, 0.55]].forEach(function (s) {
                var sp = new THREE.Mesh(new THREE.SphereGeometry(s[3], 24, 18), mat(0xf4f8ff));
                sp.position.set(s[0], s[1], s[2]);
                body.add(sp);
            });
        }
        g.add(body);
        // every part of the node is clickable
        g.traverse(function (o) { o.userData.key = key; });

        var label = makeLabel(n.title, n.sub || n.model, 512, 128, 3.4, 0.85);
        label.position.set(0, 2.1 + (n.kind === "cloud" ? 0.3 : 0), 0);
        label.userData.key = key;
        g.add(label);

        scene.add(g);
        nodeGroups[key] = g;
    });

    // ---------- build links ----------
    var linkObjs = [];
    LINKS.forEach(function (l) {
        var p1 = vec(NODES[l.a].pos).add(new THREE.Vector3(0, 0.45, 0));
        var p2 = vec(NODES[l.b].pos).add(new THREE.Vector3(0, 0.45, 0));
        var dir = new THREE.Vector3().subVectors(p2, p1);
        var len = dir.length();
        var tube = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, len, 10), mat(COLOR.unknown));
        tube.position.copy(p1).add(p2).multiplyScalar(0.5);
        tube.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
        scene.add(tube);

        var mid = makeLabel(l.mid, "", 320, 80, 2.4, 0.6);
        mid.position.copy(p1).add(p2).multiplyScalar(0.5).add(new THREE.Vector3(0, 0.55, 0));
        scene.add(mid);

        if (l.la) {
            var sa = makeLabel(l.la, "", 200, 80, 1.1, 0.44);
            sa.position.copy(p1).lerp(p2, 0.12).add(new THREE.Vector3(0, 0.35, 0));
            scene.add(sa);
        }
        if (l.lb) {
            var sb = makeLabel(l.lb, "", 200, 80, 1.1, 0.44);
            sb.position.copy(p1).lerp(p2, 0.88).add(new THREE.Vector3(0, 0.35, 0));
            scene.add(sb);
        }

        // two small "packets" that travel along an active link
        var packets = [];
        for (var k = 0; k < 2; k++) {
            var pk = new THREE.Mesh(new THREE.SphereGeometry(0.14, 12, 10), mat(0xffffff));
            pk.visible = false;
            scene.add(pk);
            packets.push({ mesh: pk, offset: k * 0.5 });
        }
        linkObjs.push({ def: l, tube: tube, p1: p1, p2: p2, packets: packets });
    });

    // ---------- apply live status ----------
    function stateOf(name) {
        if (name === "host" || name === "cloud") { return "online"; }
        if (status[name] === true) { return "online"; }
        if (status[name] === false) { return "offline"; }
        return "unknown";
    }

    function refreshColors() {
        Object.keys(nodeGroups).forEach(function (k) {
            nodeGroups[k].userData.disc.material.color.setHex(COLOR[stateOf(k)]);
        });
        linkObjs.forEach(function (lk) {
            // a link is up only when both of its ends are reachable
            var sa = stateOf(lk.def.a), sb = stateOf(lk.def.b);
            var s = (sa === "offline" || sb === "offline") ? "offline" : ((sa === "unknown" || sb === "unknown") ? "unknown" : "online");
            lk.tube.material.color.setHex((s === "online" && lk.def.data) ? COLOR.data : COLOR[s]);
            lk.active = (s === "online");
        });
    }

    var statusLine = document.getElementById("sceneStatus");

    function loadStatus() {
        fetch("/api/devices/status", { credentials: "same-origin" })
            .then(function (r) {
                if (!r.ok) { throw new Error("status " + r.status); }
                return r.json();
            })
            .then(function (data) {
                var on = 0, off = 0, last = "";
                (data.devices || []).forEach(function (d) {
                    status[d.name] = !!d.online;
                    details[d.name] = d;
                    if (d.online) { on++; } else { off++; }
                    last = d.last_checked || last;
                });
                refreshColors();
                if (statusLine) { statusLine.textContent = "Live from EVE-NG lab: " + on + " online, " + off + " offline (checked " + last + ")"; }
                showInfo(selected);
            })
            .catch(function () {
                if (statusLine) { statusLine.textContent = "Could not read device status. Are you signed in and is the app running?"; }
            });
    }

    // ---------- info panel ----------
    var infoBox = document.getElementById("info");
    var selected = null;
    var live = {};       // device name -> { ifaces, uptime, error, at }
    var loading = {};

    function api(device, command) {
        return fetch("/api/cli", {
            method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ device: device, command: command })
        }).then(function (r) { return r.json(); });
    }

    // one small sphere per interface above the device: green up/up, amber up/down, red down
    function setLeds(key, ifaces) {
        var g = nodeGroups[key];
        if (g.userData.leds) { g.remove(g.userData.leds); }
        var grp = new THREE.Group();
        ifaces.forEach(function (it, i) {
            var c = (it.status === "up" && it.proto === "up") ? COLOR.online : (it.status === "up" ? 0xe6a100 : COLOR.offline);
            var led = new THREE.Mesh(new THREE.SphereGeometry(0.11, 12, 10), mat(c));
            led.position.set((i - (ifaces.length - 1) / 2) * 0.34, 1.0, 0);
            led.userData.key = key;
            grp.add(led);
        });
        g.add(grp);
        g.userData.leds = grp;
    }

    function fetchLive(key) {
        loading[key] = true; showInfo(key);
        api(key, "show ip interface brief").then(function (res) {
            if (!res.success) { throw new Error(res.error || "command failed"); }
            var ifaces = [];
            res.output.split("\n").forEach(function (line) {
                var m = line.match(/^(\S+)\s+(\S+)\s+\S+\s+\S+\s+(administratively down|up|down)\s+(up|down)/);
                if (m && m[1] !== "Interface") { ifaces.push({ name: m[1], ip: m[2], status: m[3], proto: m[4] }); }
            });
            live[key] = { ifaces: ifaces, uptime: "", error: "", at: new Date().toTimeString().slice(0, 8) };
            setLeds(key, ifaces);
            return api(key, "show version | include uptime");
        }).then(function (res) {
            if (res && res.success) {
                var m = res.output.match(/uptime is (.+)/);
                if (m) { live[key].uptime = m[1].trim(); }
            }
        }).catch(function (err) {
            live[key] = { ifaces: [], uptime: "", error: String(err.message || err), at: "" };
        }).then(function () { loading[key] = false; showInfo(selected); });
    }

    function renderLive(lv) {
        if (lv.error) { infoBox.appendChild(row("Live details", "Failed: " + lv.error)); return; }
        infoBox.appendChild(row("Uptime", lv.uptime || "unknown"));
        infoBox.appendChild(row("Interfaces (read at " + lv.at + ")", "dots above the device: green = up/up, amber = up/down, red = down"));
        var t = document.createElement("table");
        var h = t.insertRow();
        ["Interface", "IP address", "Status", "Protocol"].forEach(function (x) {
            var c = document.createElement("th"); c.textContent = x; h.appendChild(c);
        });
        lv.ifaces.forEach(function (it) {
            var r = t.insertRow();
            [it.name, it.ip, it.status, it.proto].forEach(function (x) { r.insertCell().textContent = x; });
        });
        infoBox.appendChild(t);
    }

    function row(label, value) {
        var p = document.createElement("p");
        var b = document.createElement("b");
        b.textContent = label + ": ";
        p.appendChild(b);
        p.appendChild(document.createTextNode(value));
        return p;
    }

    function showInfo(key) {
        if (!infoBox) { return; }
        infoBox.innerHTML = "";
        if (!key) {
            infoBox.appendChild(row("Selected", "Click a device in the 3D view to see its details."));
            return;
        }
        var n = NODES[key], d = details[key] || {};
        infoBox.appendChild(row("Name", n.title));
        if (n.model) { infoBox.appendChild(row("Model", n.model)); }
        if (n.role)  { infoBox.appendChild(row("Role", n.role)); }
        infoBox.appendChild(row("Address", d.host ? d.host + "/24" : (n.sub || "-")));
        if (n.iface) { infoBox.appendChild(row("Management interface", n.iface)); }
        infoBox.appendChild(row("SSH status", stateOf(key).toUpperCase()));
        if (d.last_checked) { infoBox.appendChild(row("Last checked", d.last_checked)); }
        var num = 0;
        LINKS.forEach(function (l) {
            var text = null;
            if (l.a === key) { text = (l.la || "-") + " to " + NODES[l.b].title + " " + (l.lb || ""); }
            else if (l.b === key) { text = (l.lb || "-") + " to " + NODES[l.a].title + " " + (l.la || ""); }
            if (text) { num++; infoBox.appendChild(row("Link " + num + (l.data ? " (data)" : " (management)"), text)); }
        });
        if (n.kind === "router" || n.kind === "switch") {
            var btn = document.createElement("button");
            btn.type = "button"; btn.className = "small-btn";
            btn.textContent = loading[key] ? "Loading..." : "Load live details";
            btn.disabled = !!loading[key];
            btn.addEventListener("click", function () { fetchLive(key); });
            infoBox.appendChild(btn);
            if (live[key]) { renderLive(live[key]); }
        }
    }

    // ---------- camera: drag to rotate, wheel to zoom ----------
    var theta = 0.55, phi = 1.0, radius = 19, autoRotate = false;
    var DEFAULT = { theta: theta, phi: phi, radius: radius };

    function placeCamera() {
        camera.position.set(
            radius * Math.sin(phi) * Math.sin(theta),
            radius * Math.cos(phi),
            radius * Math.sin(phi) * Math.cos(theta));
        camera.lookAt(0, 0.5, -1);
    }

    var dragging = false, moved = 0, lastX = 0, lastY = 0;
    var el = renderer.domElement;
    el.style.touchAction = "none";
    el.addEventListener("pointerdown", function (e) { dragging = true; moved = 0; lastX = e.clientX; lastY = e.clientY; el.setPointerCapture(e.pointerId); });
    el.addEventListener("pointermove", function (e) {
        if (!dragging) { hover(e); return; }
        var dx = e.clientX - lastX, dy = e.clientY - lastY;
        lastX = e.clientX; lastY = e.clientY; moved += Math.abs(dx) + Math.abs(dy);
        theta -= dx * 0.006;
        phi = Math.min(1.45, Math.max(0.25, phi - dy * 0.006));
    });
    el.addEventListener("pointerup", function (e) {
        dragging = false;
        if (moved < 5) { pick(e); }
    });
    el.addEventListener("wheel", function (e) {
        e.preventDefault();
        radius = Math.min(34, Math.max(8, radius + e.deltaY * 0.02));
    }, { passive: false });

    // ---------- click to select ----------
    var ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
    function hit(e) {
        var r = el.getBoundingClientRect();
        mouse.x = ((e.clientX - r.left) / r.width) * 2 - 1;
        mouse.y = -((e.clientY - r.top) / r.height) * 2 + 1;
        ray.setFromCamera(mouse, camera);
        var hits = ray.intersectObjects(scene.children, true);
        for (var i = 0; i < hits.length; i++) {
            if (hits[i].object.userData.key) { return hits[i].object.userData.key; }
        }
        return null;
    }
    function pick(e) { selected = hit(e); showInfo(selected); }
    var hovered = null;
    function hover(e) {
        var k = hit(e);
        if (k !== hovered) { hovered = k; el.style.cursor = k ? "pointer" : "default"; }
    }

    // ---------- buttons ----------
    var btnRotate = document.getElementById("btnRotate");
    var btnReset = document.getElementById("btnReset");
    var btnRefresh = document.getElementById("btnRefresh");
    if (btnRotate) { btnRotate.addEventListener("click", function () { autoRotate = !autoRotate; btnRotate.textContent = autoRotate ? "Stop rotation" : "Auto-rotate"; }); }
    if (btnReset) { btnReset.addEventListener("click", function () { theta = DEFAULT.theta; phi = DEFAULT.phi; radius = DEFAULT.radius; }); }
    if (btnRefresh) { btnRefresh.addEventListener("click", loadStatus); }

    // ---------- resize + render loop ----------
    function resize() {
        var w = box.clientWidth, h = box.clientHeight;
        renderer.setSize(w, h);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
    }
    window.addEventListener("resize", resize);

    var clock = 0;
    function animate() {
        requestAnimationFrame(animate);
        clock += 0.006;
        if (autoRotate && !dragging) { theta += 0.004; }
        placeCamera();
        linkObjs.forEach(function (lk) {
            lk.packets.forEach(function (p) {
                p.mesh.visible = !!lk.active;
                p.mesh.scale.setScalar((lk.def.a === selected || lk.def.b === selected) ? 1.8 : 1);
                if (lk.active) {
                    var t = (clock + p.offset) % 1;
                    p.mesh.position.lerpVectors(lk.p1, lk.p2, t);
                }
            });
        });
        Object.keys(nodeGroups).forEach(function (k) {
            var cur = nodeGroups[k].scale.x, target = (k === hovered || k === selected) ? 1.08 : 1;
            nodeGroups[k].scale.setScalar(cur + (target - cur) * 0.2);
        });
        selRing.visible = !!selected;
        if (selected) {
            selRing.position.set(NODES[selected].pos[0], 0.12, NODES[selected].pos[2]);
            selRing.scale.setScalar(1 + 0.08 * Math.sin(clock * 12));
        }
        renderer.render(scene, camera);
    }

    resize();
    refreshColors();
    showInfo(null);
    loadStatus();
    setInterval(loadStatus, 10000);   // re-check the lab every 10 seconds
    animate();
})();