"""Drives the real window (hidden): add songs, install, undo. python teste_janela.py GAME FFMPEG [STATION]
GAME is only read: the songs go into a sparse copy of audio.rpf in a temporary folder on the same drive."""
import os, shutil, struct, subprocess, sys, tempfile, time

import app
from radioswap import awc, easy, lang

GAME, FF, SLUG = sys.argv[1], sys.argv[2], (sys.argv[3:] or ["st_113d74000"])[0]
LIMIT = int(os.environ.get("LIMITE", 300))  # seconds a step may take
tmp = tempfile.mkdtemp(prefix="radioswap_teste_")
try:
    game, port, music = (os.path.join(tmp, x) for x in ("jogo", "port", "musicas"))
    for d in (game, port, music):
        os.makedirs(d)
    open(os.path.join(port, "vodka-continued.exe"), "w").close()
    one = [s for s in easy.stations() if s["slug"] == SLUG]
    easy.stations, easy.CLUBS = lambda: one, ()
    st = easy.usable_stations(easy.check_game(GAME))
    src, dst = os.path.join(GAME, "audio.rpf"), os.path.join(game, "audio.rpf")
    open(dst, "w").close()
    subprocess.run(["fsutil", "sparse", "setflag", dst], check=True, capture_output=True)
    before = {}
    with open(dst, "r+b") as f:
        f.seek(os.path.getsize(src) - 1)  # (truncate would write 26 GB of noughts)
        f.write(b"\0")
        for s in st[0]["slots"]:
            before[s["src"]] = bytes(awc.Container(src, int(s["src"], 16)).data)
            f.seek(int(s["src"], 16))
            f.write(before[s["src"]])
    shutil.copy(os.path.join(GAME, "data.rpf"), game)
    ui = os.path.join("data", "ttdb", "ui")
    os.makedirs(os.path.join(game, ui))
    os.link(os.path.join(GAME, ui, "ttdb_ui.ttpf"), os.path.join(game, ui, "ttdb_ui.ttpf"))  # only read
    for i in range(3):
        subprocess.run([FF, "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={300 + 200 * i}:duration={150 + 20 * i}",
                        "-metadata", f"title=Teste {i}", os.path.join(music, f"{i}.mp3")], check=True)

    said = []
    app.ffmpeg = lambda: FF
    app.messagebox.showinfo = lambda t, x: said.append(x)
    app.messagebox.showerror = lambda t, x: said.append("ERRO " + x)
    app.messagebox.askyesno = lambda t, x: True
    lang.LANG = "pt"
    w = app.App()
    w.withdraw()
    seen = set()
    w.msg.trace_add("write", lambda *_: seen.add(w.msg.get()))

    def wait(what):
        t = time.time()
        while w.busy or not w.q.empty():
            w.update()
            assert time.time() - t < LIMIT, f"stuck: {what}: {w.msg.get()}"
            time.sleep(.01)

    def now():
        with open(dst, "rb") as f:
            return {s: (f.seek(int(s, 16)), f.read(len(b)))[1] for s, b in before.items()}

    w.set_runner(port)
    w.set_game(game)
    wait("game")
    w.add([music])
    wait("songs")
    assert [s["title"] for s in w.songs] == ["Teste 0", "Teste 1", "Teste 2"], w.songs
    assert any("(1 de 3)" in m for m in seen), seen
    w.name.set("Radio Teste")
    w.install()
    wait("install")
    assert not any(x.startswith("ERRO") for x in said) and w.msg.get() == "Pronto!", said
    assert all(now()[s] != b for s, b in before.items()), "a slot kept its song"
    assert easy.load_state(port)["stations"][SLUG]["name"] == "Radio Teste"
    w.undo(True)
    wait("undo")
    assert now() == before, "undo is not exact"
    # one bad update must not stop the window
    w.q.put(lambda: 1 / 0)
    w.q.put(lambda: w.msg.set("viva"))
    t = time.time()
    while w.msg.get() != "viva":
        w.update()
        assert time.time() - t < 5, "the window died"
    w.destroy()
    print("ok:", len(before), "slots,", said)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    if os.path.exists("erro.txt"):
        os.remove("erro.txt")
