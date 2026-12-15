"""The window's language: Portuguese or English. Texts are written in Portuguese in the code and `_` gives
the English one when the window is in English. The choice follows Windows the first time and is kept in
`idioma.txt` beside the program once the user switches."""
import os

LANG = "pt"

EN = {
    # window
    "Comece escolhendo a pasta do VODKA.": "Start by choosing your VODKA folder.",
    "1. Pastas": "1. Folders",
    "VODKA (onde fica o vodka.exe)": "VODKA (where vodka.exe is)",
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
    "Pasta do VODKA": "VODKA folder",
    "Agora escolha a pasta do jogo.": "Now choose the game folder.",
    "Pasta do jogo": "Game folder",
    "mixagem": "mix",
    "{n} espaços": "{n} slots",
    "Escolha a rádio e adicione as músicas.": "Choose the station and add your songs.",
    "Lendo as rádios do jogo...": "Reading the game's stations...",
    "Corrigindo os nomes das rádios já instaladas...": "Fixing the names of the stations already installed...",
    "Pronto: os nomes de personagens e carros foram corrigidos.": "Done: character and car names are fixed.",
    "A versão anterior trocava nomes de personagens e carros no jogo.\n\nJá corrigi as rádios instaladas. Suas músicas continuam iguais.":
        "The previous version changed character and car names in the game.\n\nThe installed stations are fixed now. Your songs stay the same.",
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
    "Escolha primeiro a pasta do VODKA e a pasta do jogo.": "First choose the VODKA folder and the game folder.",
    "Pronto!": "Done!",
    "Pronto! Abra o jogo pelo VODKA e vá até a boate.": "Done! Start the game from VODKA and go to the club.",
    "Rádio instalada. Abra o jogo pelo VODKA e procure a rádio na roda do carro.":
        "Station installed. Start the game from VODKA and find the station in the radio wheel.",
    "A rádio {name} não foi trocada.": "The station {name} hasn't been swapped.",
    "Voltar a rádio {name} ao original?": "Put the station {name} back to the original?",
    "Voltar todas as rádios ao original?": "Put every station back to the original?",
    "Devolvendo as músicas originais...": "Putting the original songs back...",
    "Pronto, voltou ao original.": "Done, it's back to the original.",
    "English": "Português",
    # easy.py
    "BOATE: The Vault (e a rádio secreta dela)": "CLUB: The Vault (and its secret station)",
    "BOATE: set do Bodega the DJ (Vice City Rap Radio)": "CLUB: Bodega the DJ set (Vice City Rap Radio)",
    "Não achei o vodka.exe nessa pasta. Escolha a pasta onde o VODKA está instalado.":
        "vodka.exe isn't in that folder. Choose the folder where VODKA is installed.",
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
    "Esse VODKA já tem rádios trocadas em outra pasta do jogo. Desfaça lá primeiro.":
        "This VODKA already has stations swapped in another game folder. Undo them there first.",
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


def _(text, **values):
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
