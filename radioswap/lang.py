"""The window's language: Portuguese or English. Texts are written in Portuguese in the code and `_` gives
the English one when the window is in English. The choice follows Windows the first time and is kept in
`idioma.txt` beside the program once the user switches."""
import os

LANG = "pt"

EN = {
    # window
    "Comece escolhendo a pasta do port.": "Start by choosing your port's folder.",
    "1. Pastas": "1. Folders",
    "Port (vodka.exe, victory-amd.exe, darner.exe...)": "Port (vodka.exe, victory-amd.exe, darner.exe...)",
    "Jogo (onde fica o audio.rpf)": "Game (where audio.rpf is)",
    "Escolher...": "Browse...",
    "2. Rádio": "2. Station",
    "Trocar a rádio": "Station to swap",
    "Nome novo (opcional)": "New name (optional)",
    "Logo (opcional)": "Logo (optional)",
    "nenhuma imagem escolhida": "no image chosen",
    "Escolher imagem...": "Choose image...",
    "Instalar a rádio": "Install station",
    "Desfazer tudo": "Undo all",
    "Desfazer esta rádio": "Undo this station",
    "3. Músicas (dois cliques no título ou no artista para corrigir)": "3. Songs (double-click a title or artist to edit it)",
    "Adicionar pasta...": "Add folder...",
    "Adicionar arquivos...": "Add files...",
    "Tirar selecionadas": "Remove selected",
    "Título": "Title",
    "Artista": "Artist",
    "Duração": "Length",
    "{text} ({i} de {n})": "{text} ({i} of {n})",
    "Deu um erro inesperado: {e}\n\nOs detalhes estão em erro.txt, ao lado do programa.":
        "Something unexpected went wrong: {e}\n\nThe details are in erro.txt, next to the program.",
    "Atualizar para {v}": "Update to {v}",
    "Saiu a versão {v}. Clique em Atualizar: leva alguns segundos.": "Version {v} is out. Click Update: it takes a few seconds.",
    "Baixando a atualização...": "Downloading the update...",
    "Pasta do port": "Port folder",
    "Agora escolha a pasta do jogo.": "Now choose the game folder.",
    "Pasta do jogo": "Game folder",
    "mixagem": "mix",
    "{n} espaços": "{n} slots",
    "Escolha a rádio e adicione as músicas.": "Choose the station and add your songs.",
    "Lendo as rádios do jogo...": "Reading the game's stations...",
    "Atualizando as rádios já instaladas...": "Updating the stations already installed...",
    "Pronto: as rádios instaladas foram atualizadas.": "Done: the installed stations are up to date.",
    "Atualizei o nome, os títulos e o logo das rádios já instaladas para os ports atuais.\n\nSuas músicas continuam iguais.":
        "The name, titles and logo of the installed stations were updated for the current ports.\n\nYour songs stay the same.",
    "boate: só as músicas mudam": "club: only the songs change",
    "esta rádio não aceita logo novo": "this station's logo can't be changed",
    "logo já trocado": "logo already swapped",
    "Na boate, suas músicas tocam emendadas. O barulho do público continua.": "In the club your songs play as one mix. The crowd noise stays.",
    "Nesta rádio o nome não pode ser trocado; as músicas e os títulos podem.": "This station's name can't be changed; its songs and titles can.",
    "Imagem do logo": "Logo image",
    "Imagens": "Images",
    "Não consegui abrir essa imagem.": "Couldn't open that image.",
    "Pasta com as músicas": "Folder with your songs",
    "Músicas": "Songs",
    "Não achei o ffmpeg. Extraia o zip inteiro, com a pasta ffmpeg, e abra de novo.":
        "ffmpeg is missing. Extract the whole zip, with its ffmpeg folder, and open the program again.",
    "Confira os títulos e clique em Instalar a rádio.": "Check the titles and click Install station.",
    "Nenhuma música foi encontrada aí.": "No songs were found there.",
    "{n} músicas, {m} min": "{n} songs, {m} min",
    "Escolha primeiro a pasta do port e a pasta do jogo.": "First choose the port folder and the game folder.",
    "Pronto!": "Done!",
    "Pronto! Abra o jogo e vá até a boate.": "Done! Start the game and go to the club.",
    "Rádio instalada. Abra o jogo e procure a rádio na roda do carro.":
        "Station installed. Start the game and find the station in the radio wheel.",
    "A rádio {name} não foi trocada.": "The station {name} hasn't been swapped.",
    "Voltar a rádio {name} ao original?": "Put the station {name} back to the original?",
    "Voltar todas as rádios ao original?": "Put every station back to the original?",
    "Devolvendo as músicas originais...": "Putting the original songs back...",
    "Pronto, voltou ao original.": "Done, it's back to the original.",
    "English": "Português",
    # easy.py
    "BOATE: The Vault (e a rádio secreta dela)": "CLUB: The Vault (and its secret station)",
    "BOATE: set do Bodega the DJ (Vice City Rap Radio)": "CLUB: Bodega the DJ set (Vice City Rap Radio)",
    "Não achei o port nessa pasta. Escolha a pasta onde fica o programa dele (vodka.exe, victory-amd.exe, darner.exe...).":
        "The port isn't in that folder. Choose the folder with its program (vodka.exe, victory-amd.exe, darner.exe...).",
    "Essa não é a pasta do jogo: faltam o audio.rpf e o data.rpf.": "That isn't the game folder: audio.rpf and data.rpf are missing.",
    "Essa versão do jogo não é a 1.0.2.1 (Xbox Series). Só ela é suportada.":
        "This game version isn't 1.0.2.1 (Xbox Series). Only that one is supported.",
    "Feche o jogo antes de continuar. Se ele já está fechado, o audio.rpf está como somente leitura: tire essa opção nas Propriedades do arquivo.":
        "Close the game first. If it is already closed, audio.rpf is read-only: turn that off in the file's Properties.",
    "O áudio dessa boate não é o esperado.": "This club's audio isn't what was expected.",
    "Os títulos não cabem no espaço do jogo. Encurte os nomes das músicas.": "The titles don't fit in the game's space. Shorten the song names.",
    "Gravando nomes e títulos": "Writing names and titles",
    "Alguns títulos foram encurtados para {n} letras, o que cabe no jogo.": "Some titles were shortened to {n} letters, which is what fits in the game.",
    "{n} espaço(s) tocam a sua música, mas continuam com o título original: o jogo não deixa trocar.":
        "{n} slot(s) play your song but keep the original title: the game doesn't let it change.",
    "Adicione pelo menos uma música.": "Add at least one song.",
    "Esse port já tem rádios trocadas em outra pasta do jogo. Desfaça lá primeiro.":
        "This port already has stations swapped in another game folder. Undo them there first.",
    "Encaixando as músicas": "Fitting the songs",
    "Para a boate, use músicas de pelo menos 30 segundos.": "For the club, use songs of at least 30 seconds.",
    "Falta espaço em disco: deixe pelo menos 2 GB livres.": "Not enough disk space: leave at least 2 GB free.",
    "Montando a mixagem, em segundos": "Building the mix, in seconds",
    "Convertendo: ": "Converting: ",
    "Gravando as músicas no jogo": "Writing the songs into the game",
    "O audio.rpf não gravou certo. Verifique o disco e clique em Desfazer.": "audio.rpf wasn't written correctly. Check the disk and click Undo.",
    "{n} música(s) ficaram de fora por falta de espaço.": "{n} song(s) were left out for lack of room.",
    "O backup está danificado. Nada foi mudado.": "The backup is damaged. Nothing was changed.",
}


def _(text, /, **values):  # a value may be called `text` too
    out = EN.get(text, text) if LANG == "en" else text
    return out.format(**values) if values else out


def start(folder):
    """Picks the language: the saved choice, else Windows' own."""
    global LANG
    try:
        with open(os.path.join(folder, "idioma.txt"), encoding="utf-8") as f:
            LANG = "en" if f.read().strip() == "en" else "pt"
            return
    except OSError:
        pass
    try:
        import ctypes
        LANG = "pt" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x16 else "en"
    except (AttributeError, OSError):
        LANG = "en"


def switch(folder):
    global LANG
    LANG = "en" if LANG == "pt" else "pt"
    try:
        with open(os.path.join(folder, "idioma.txt"), "w", encoding="utf-8") as f:
            f.write(LANG)
    except OSError:
        pass
