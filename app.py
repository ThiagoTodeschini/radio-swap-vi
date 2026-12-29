"""Radio Swap VI, the window. `python app.py`, or the packaged RadioSwap.exe."""
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, simpledialog, ttk

from radioswap import easy, lang, plan, update
from radioswap.lang import _

HERE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))


def ffmpeg():
    import shutil
    local = os.path.join(HERE, "ffmpeg", "ffmpeg.exe")
    return local if os.path.isfile(local) else shutil.which("ffmpeg")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Radio Swap VI {update.VERSION}")
        self.geometry("820x690")
        self.minsize(720, 600)
        self.songs, self.stations, self.logo, self.busy, self.q = [], [], None, False, queue.Queue()
        self.runner, self.game = tk.StringVar(), tk.StringVar()
        self.name, self.msg = tk.StringVar(), tk.StringVar(value=_("Comece escolhendo a pasta do port."))
        self.controls, self.again = [], False
        pad = dict(padx=12, pady=5)

        f = ttk.LabelFrame(self, text=_("1. Pastas"))
        f.pack(fill="x", **pad)
        f.columnconfigure(1, weight=1)
        for r, (label, var, cmd) in enumerate(((_("Port (vodka.exe, victory-amd.exe, darner.exe...)"), self.runner, self.pick_runner),
                                               (_("Jogo (onde fica o audio.rpf)"), self.game, self.pick_game))):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", padx=8, pady=4)
            ttk.Entry(f, textvariable=var, state="readonly").grid(row=r, column=1, sticky="ew", pady=4)
            self.button(f, _("Escolher..."), cmd).grid(row=r, column=2, padx=8)

        f = ttk.LabelFrame(self, text=_("2. Rádio"))
        f.pack(fill="x", **pad)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=_("Trocar a rádio")).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        self.combo = ttk.Combobox(f, state="readonly")
        self.combo.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, 8), pady=4)
        self.combo.bind("<<ComboboxSelected>>", lambda e: self.station_changed())
        ttk.Label(f, text=_("Nome novo (opcional)")).grid(row=1, column=0, sticky="w", padx=8, pady=4)
        self.name_entry = ttk.Entry(f, textvariable=self.name)
        self.name_entry.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(0, 8), pady=4)
        ttk.Label(f, text=_("Logo (opcional)")).grid(row=2, column=0, sticky="w", padx=8, pady=4)
        self.logo_label = ttk.Label(f, text=_("nenhuma imagem escolhida"))
        self.logo_label.grid(row=2, column=1, sticky="w", pady=4)
        self.logo_button = self.button(f, _("Escolher imagem..."), self.pick_logo)
        self.logo_button.grid(row=2, column=2, padx=8)

        # the bottom goes in first, so a small window shrinks the list and not the buttons
        f = ttk.Frame(self)
        f.pack(fill="x", side="bottom", **pad)
        self.bar = ttk.Progressbar(f)
        self.bar.pack(fill="x", pady=4)
        ttk.Label(f, textvariable=self.msg, wraplength=780, justify="left").pack(anchor="w")
        g0 = g = ttk.Frame(f)
        g.pack(fill="x", pady=8)
        self.button(g, _("Instalar a rádio"), self.install).pack(side="right")
        self.button(g, _("Desfazer tudo"), lambda: self.undo(False)).pack(side="left")
        self.button(g, _("Desfazer esta rádio"), lambda: self.undo(True)).pack(side="left", padx=8)

        f = ttk.LabelFrame(self, text=_("3. Músicas (dois cliques no título ou no artista para corrigir)"))
        f.pack(fill="both", expand=True, **pad)
        g = ttk.Frame(f)
        g.pack(fill="x", padx=8, pady=4)
        self.button(g, _("Adicionar pasta..."), self.add_folder).pack(side="left")
        self.button(g, _("Adicionar arquivos..."), self.add_files).pack(side="left", padx=6)
        self.button(g, _("Tirar selecionadas"), self.remove).pack(side="left")
        self.count = ttk.Label(g)
        self.count.pack(side="right")
        g = ttk.Frame(f)
        g.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tree = ttk.Treeview(g, columns=("t", "a", "d"), show="headings")
        for c, text, w in (("t", _("Título"), 360), ("a", _("Artista"), 240), ("d", _("Duração"), 80)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, stretch=c != "d")
        sb = ttk.Scrollbar(g, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self.edit)
        self.update_button = self.button(g0, "", self.get_update)
        self.button(g0, _("English"), self.switch_language).pack(side="right", padx=8)
        self.pumping = self.after(80, self.pump)
        if getattr(sys, "frozen", False):
            update.tidy(HERE)
            threading.Thread(target=self.look_for_update, daemon=True).start()
        for d in (HERE, os.path.dirname(HERE), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "VODKA")):
            try:
                self.set_runner(easy.runner_dir(d))
                break
            except easy.Problem:
                pass

    def button(self, parent, text, cmd):
        b = ttk.Button(parent, text=text, command=cmd)
        self.controls.append(b)
        return b

    # work goes to a thread; the window is only touched from here
    def pump(self):
        self.pumping = self.after(80, self.pump)  # first: an error below must not stop the window
        while not self.q.empty():
            self.q.get()()

    def report_callback_exception(self, *error):
        with open(os.path.join(HERE, "erro.txt"), "w", encoding="utf-8") as f:
            traceback.print_exception(*error, file=f)

    def destroy(self):
        if getattr(self, "pumping", None):
            self.after_cancel(self.pumping)
        super().destroy()

    def progress(self, i, n, text):
        self.q.put(lambda: (self.bar.configure(maximum=n, value=i), self.msg.set(_("{text} ({i} de {n})", text=text, i=i, n=n) if i else text)))

    def work(self, job, done):
        if self.busy:
            return
        self.busy = True
        for b in self.controls:
            b.state(["disabled"])
        self.combo.state(["disabled"])

        def end(then):
            self.busy = False
            for b in self.controls:
                b.state(["!disabled"])
            self.combo.state(["!disabled"])
            self.bar.configure(value=0)
            self.station_changed(False)
            then()

        def run():
            try:
                r = job()
                self.q.put(lambda: end(lambda: done(r)))
            except easy.Problem as e:
                text = str(e)
                self.q.put(lambda: end(lambda: self.fail(text)))
            except Exception as e:
                with open(os.path.join(HERE, "erro.txt"), "w", encoding="utf-8") as f:
                    f.write(traceback.format_exc())
                text = _("Deu um erro inesperado: {e}\n\nOs detalhes estão em erro.txt, ao lado do programa.", e=e)
                self.q.put(lambda: end(lambda: self.fail(text)))

        threading.Thread(target=run, daemon=True).start()

    # update
    def look_for_update(self):
        try:
            new = update.check(os.environ.get("RADIOSWAP_UPDATE_URL"))
        except Exception:  # no network is no problem
            return
        if new:
            self.q.put(lambda: self.offer(new))

    def offer(self, new):
        self.new = new
        self.update_button.configure(text=_("Atualizar para {v}", v=new["version"]))
        self.update_button.pack(side="right", padx=8)
        self.msg.set(_("Saiu a versão {v}. Clique em Atualizar: leva alguns segundos.", v=new["version"]))

    def switch_language(self):
        if self.busy:
            return
        lang.switch(HERE)
        self.again = True
        self.destroy()

    def get_update(self):
        self.msg.set(_("Baixando a atualização..."))
        self.work(lambda: update.apply(self.new, HERE), lambda r: (update.restart(), self.destroy()))

    def fail(self, text):
        self.msg.set(text.split("\n")[0])
        messagebox.showerror("Radio Swap VI", text)

    # folders
    def pick_runner(self):
        d = filedialog.askdirectory(title=_("Pasta do port"))
        if d:
            try:
                self.set_runner(easy.runner_dir(d))
            except easy.Problem as e:
                self.fail(str(e))

    def set_runner(self, d):
        self.runner.set(os.path.normpath(d))
        game = easy.load_state(d).get("game") or easy.game_of(d)
        if game:
            self.set_game(game)
        elif not self.game.get():
            self.msg.set(_("Agora escolha a pasta do jogo."))

    def pick_game(self):
        d = filedialog.askdirectory(title=_("Pasta do jogo"))
        if d:
            self.set_game(d)

    def set_game(self, d):
        d = os.path.normpath(d)

        def done(st):
            self.game.set(d)
            self.stations = st
            self.combo["values"] = [f"{s['name']}  ({_('mixagem') if s.get('club') else _('{n} espaços', n=len(s['slots']))}, "
                                    f"{sum(x['seconds'] for x in s['slots']) / 60:.0f} min)" for s in st]
            if st and self.combo.current() < 0:
                self.combo.current(0)
            self.station_changed()
            self.msg.set(_("Escolha a rádio e adicione as músicas."))
            self.repair()

        self.msg.set(_("Lendo as rádios do jogo..."))
        self.work(lambda: easy.usable_stations(easy.check_game(d)), done)

    def repair(self):
        runner = self.runner.get()
        if not runner or not easy.outdated(runner):
            return
        self.msg.set(_("Atualizando as rádios já instaladas..."))
        self.work(lambda: easy.repair(runner, self.progress), lambda r: (
            self.msg.set(_("Pronto: as rádios instaladas foram atualizadas.")),
            messagebox.showinfo("Radio Swap VI", _("Atualizei o nome, os títulos e o logo das rádios já instaladas para os ports atuais.\n\nSuas músicas continuam iguais."))))

    def station(self):
        i = self.combo.current()
        return self.stations[i] if 0 <= i < len(self.stations) else None

    def station_changed(self, reload=True):
        s = self.station()
        if not s:
            return
        self.name_entry.state(["!disabled" if s["can_name"] else "disabled"])
        self.logo_button.state(["!disabled" if s["can_logo"] and not self.busy else "disabled"])
        if reload:
            mine = easy.load_state(self.runner.get())["stations"].get(s["slug"], {}) if self.runner.get() else {}
            self.name.set(mine.get("name", ""))
            self.logo = None
            self.logo_label.configure(text=_("boate: só as músicas mudam") if s.get("club") else _("esta rádio não aceita logo novo") if not s["can_logo"] else
                                      _("logo já trocado") if mine.get("logo") else _("nenhuma imagem escolhida"))
            if s.get("club"):
                self.msg.set(_("Na boate, suas músicas tocam emendadas. O barulho do público continua."))
            elif not s["can_name"]:
                self.msg.set(_("Nesta rádio o nome não pode ser trocado; as músicas e os títulos podem."))

    def pick_logo(self):
        f = filedialog.askopenfilename(title=_("Imagem do logo"), filetypes=[(_("Imagens"), "*.png *.jpg *.jpeg *.webp *.bmp")])
        if f:
            try:
                from PIL import Image, ImageTk
                with Image.open(f) as im:
                    self.photo = ImageTk.PhotoImage(easy.square(im, 48))
                self.logo = f
                self.logo_label.configure(image=self.photo, text="  " + os.path.basename(f), compound="left")
            except Exception:
                self.fail(_("Não consegui abrir essa imagem."))

    # songs
    def add_folder(self):
        d = filedialog.askdirectory(title=_("Pasta com as músicas"))
        if d:
            self.add([d])

    def add_files(self):
        self.add(filedialog.askopenfilenames(title=_("Músicas"), filetypes=[(_("Músicas"), " ".join("*" + x for x in plan.AUDIO))]))

    def add(self, paths):
        if not paths:
            return
        ff = ffmpeg()
        if not ff:
            return self.fail(_("Não achei o ffmpeg. Extraia o zip inteiro, com a pasta ffmpeg, e abra de novo."))

        def done(new):
            have = {s["file"] for s in self.songs}
            self.songs += [s for s in new if s["file"] not in have]
            self.show()
            self.msg.set(_("Confira os títulos e clique em Instalar a rádio.") if new else _("Nenhuma música foi encontrada aí."))

        self.work(lambda: easy.read_songs(ff, list(paths), self.progress), done)

    def show(self):
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.songs):
            self.tree.insert("", "end", str(i), values=(s["title"], s["artist"], f"{int(s['length']) // 60}:{int(s['length']) % 60:02d}"))
        self.count.configure(text=_("{n} músicas, {m} min", n=len(self.songs), m=f"{sum(s['length'] for s in self.songs) / 60:.0f}"))

    def remove(self):
        out = {int(i) for i in self.tree.selection()}
        self.songs = [s for i, s in enumerate(self.songs) if i not in out]
        self.show()

    def edit(self, event):
        row, col = self.tree.identify_row(event.y), self.tree.identify_column(event.x)
        if self.busy or not row or col not in ("#1", "#2"):
            return
        key, label = (("title", _("Título")), ("artist", _("Artista")))[col == "#2"]
        s = self.songs[int(row)]
        new = simpledialog.askstring("Radio Swap VI", label, initialvalue=s[key], parent=self)
        if new is not None and (new.strip() or key == "artist"):
            s[key] = new.strip()
            self.show()

    # the two big buttons
    def ready(self):
        if not self.runner.get() or not self.game.get() or not self.station():
            self.fail(_("Escolha primeiro a pasta do port e a pasta do jogo."))
            return False
        return True

    def install(self):
        if not self.ready():
            return
        if not self.songs:
            return self.fail(_("Adicione pelo menos uma música."))
        s, songs = self.station(), [dict(x) for x in self.songs]
        args = (ffmpeg(), self.runner.get(), self.game.get(), s, songs, self.name.get(), self.logo, self.progress)

        def done(notes):
            self.msg.set(_("Pronto!"))
            messagebox.showinfo("Radio Swap VI", "\n\n".join([_("Pronto! Abra o jogo e vá até a boate.") if s.get("club") else _("Rádio instalada. Abra o jogo e procure a rádio na roda do carro.")] + notes))

        self.work(lambda: easy.install(*args), done)

    def undo(self, one):
        if not self.ready():
            return
        runner, game, s = self.runner.get(), self.game.get(), self.station()
        if one and s["slug"] not in easy.load_state(runner)["stations"]:
            return self.fail(_("A rádio {name} não foi trocada.", name=s["name"]))
        if not messagebox.askyesno("Radio Swap VI", _("Voltar a rádio {name} ao original?", name=s["name"]) if one else _("Voltar todas as rádios ao original?")):
            return
        self.msg.set(_("Devolvendo as músicas originais..."))
        self.work(lambda: easy.undo(runner, game, s["slug"] if one else None),
                  lambda n: (self.station_changed(), self.msg.set(_("Pronto, voltou ao original."))))


def unattended(runner, game, station, name, image, *music):
    """RadioSwap.exe --auto RUNNER GAME STATION NAME IMAGE MUSIC...: the same install, result in auto.txt."""
    with open(os.path.join(HERE, "auto.txt"), "w", encoding="utf-8") as f:
        try:
            st = next(s for s in easy.usable_stations(easy.check_game(game)) if station in (s["slug"], s["name"]))
            notes = easy.install(ffmpeg(), easy.runner_dir(runner), game, st, easy.read_songs(ffmpeg(), music), name, image or None)
            f.write("\n".join(["ok"] + notes))
        except Exception:
            f.write(traceback.format_exc())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--auto"]:
        sys.exit(unattended(*sys.argv[2:]))
    if os.name == "nt":
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    lang.start(HERE)
    while True:
        app = App()
        app.mainloop()
        if not app.again:
            break
