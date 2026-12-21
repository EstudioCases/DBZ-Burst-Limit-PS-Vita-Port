"""Bake original PAL UI lettering, localized navigation and option layers."""
from pathlib import Path
import struct
import argparse
from PIL import Image,ImageChops
from ui import Cpk,read_texts,load_ui
from front import LANG,native_font,_face
from adhoc_art import LABELS,_logos,_Font
ROOT=Path(__file__).resolve().parents[1]
# Use the original localizations wherever a matching action exists.
# Keep empty numbers free for future recovery from PAL tables.
indices={'OPTION':(0,*range(1,6),*range(27,30),*range(33,41),*range(55,62),78,*range(86,93),102,103,115,116,117,118,119,120,121,122,125,126,148,149),
         'VS_COM':(1,2,5,6,9,65,68,69,70,71,72,73,76,77,280,284,*range(364,373),*range(374,381)),
         'ZCHRONICLE':(30,31,32,33,34,35,37,38,39,40),
         'TRAINING':(43,44,45,46,47,48,49,50,51,53,54,55,58,59,60,61,62,64,67,68,69,70,71,72),
         'TRIAL_SURVIVAL':(54,56,57,58,59,60,61,63,64,65,66,75,76,77,78),
         'MENUCOMMON':(12,13,14,16,30,31,34)}
loc=[
 ('Unirse a sala','Join room','Raum beitreten','Rejoindre','Entra nella stanza'),
 ('Crear sala','Create room','Raum erstellen','Créer une salle','Crea stanza'),
 ('Duelo local','Local match','Lokaler Kampf','Duel local','Duello locale'),
 ('Buscando sala Ad Hoc','Searching for room','Raumsuche','Recherche de salle','Ricerca stanza'),
 ('Esperando al rival','Waiting for opponent','Warte auf Gegner','Attente de l’adversaire','Attesa avversario'),
 ('Conexión interrumpida','Connection lost','Verbindung getrennt','Connexion interrompue','Connessione interrotta'),
 ('Configuración Ad Hoc','Ad Hoc setup','Ad-hoc-Einstellungen','Paramètres ad hoc','Impostazioni ad hoc'),
 ('Partida guardada','Game saved','Gespeichert','Partie sauvegardée','Partita salvata'),
 ('Partida cargada','Game loaded','Geladen','Partie chargée','Partita caricata'),
 ('No hay datos','No data','Keine Daten','Aucune donnée','Nessun dato'),
 ('Mostrar FPS','Show FPS','FPS anzeigen','Afficher les FPS','Mostra FPS'),
 ('Registro CSV','CSV log','CSV-Protokoll','Journal CSV','Registro CSV'),
 ('Capítulos completados','Chapters cleared','Kapitel beendet','Chapitres terminés','Capitoli completati'),
 ('Supervivencia','Survival','Überleben','Survie','Sopravvivenza'),
 ('Restablecer','Reset','Zurücksetzen','Réinitialiser','Ripristina'),
 ('Impulso','Dash','Sprint','Ruée','Scatto'),
 ('Ataque especial','Special attack','Spezialangriff','Attaque spéciale','Attacco speciale'),
 ('Salto','Jump','Sprung','Saut','Salto'),
 ('Cargar Ki','Charge Ki','Ki aufladen','Charger le Ki','Carica Ki'),
 ('No se pudo guardar','Save failed','Speicherfehler','Échec de sauvegarde','Errore di salvataggio'),
 ('¿Volver al menú principal?','Return to the main menu?','Zurück zum Hauptmenü?','Retour au menu principal ?','Tornare al menu principale?'),
 ('¿Volver a la selección?','Return to selection?','Zurück zur Auswahl?','Retour à la sélection ?','Tornare alla selezione?'),
 ('Control del rival','Opponent','Gegner','Adversaire','Avversario'),
 ('Reiniciar','Restart','Neustart','Recommencer','Ricomincia'),
 ('Siguiente batalla','Next battle','Nächster Kampf','Combat suivant','Battaglia successiva'),
 ('Conexión Ad Hoc no disponible','Ad Hoc connection unavailable','Ad-hoc nicht verfügbar','Connexion ad hoc indisponible','Ad hoc non disponibile'),
 ('Combate entre dos PS Vita cercanas.','Battle with a nearby PS Vita.','Kampf mit einer PS Vita in der Nähe.','Affrontez une PS Vita à proximité.','Sfida una PS Vita nelle vicinanze.'),
 ('Busca la sala de la otra PS Vita.','Find the other PS Vita room.','Raum der anderen PS Vita suchen.','Chercher la salle de l’autre PS Vita.','Cerca la stanza dell’altra PS Vita.'),
 ('Crea una sala para dos jugadores.','Create a two-player room.','Raum für zwei Spieler erstellen.','Créer une salle pour deux joueurs.','Crea una stanza per due giocatori.'),
 ('Búsqueda cancelada','Search canceled','Suche beendet','Recherche annulée','Ricerca annullata'),
 ('Listo','Ready','Bereit','Prêt','Pronto'),
 ('Sin respuesta del rival','Opponent timed out','Zeitüberschreitung','Délai dépassé','Tempo scaduto'),
 ('Ataque','Attack','Angriff','Attaque','Attacco'),
 ('Patada','Kick','Tritt','Coup de pied','Calcio'),
 ('Ráfaga de Ki','Ki Blast','Ki-Schuss','Vague de Ki','Onda Ki'),
 ('Mantener','Hold','Halten','Maintenir','Tieni premuto'),
 ('Entrenar','Practice','Üben','Pratiquer','Allenati'),
 ('Omitir','Skip','Überspringen','Passer','Salta'),
 ('Figura','Character','Figur','Personnage','Personaggio'),
 ('Escenario','Stage','Arena','Arène','Arena')]
def build(cpk,out,lang,letter):
    k=LANG.index(lang)
    entries=[]
    def add(key,p):entries.append((key,p))
    for group,ids in indices.items():
        cmd=read_texts(cpk.read('PAC/'+lang+'/FIX/LONG2_'+group+'.BIN'))
        for i in ids:
            text=cmd[i].strip().replace('Xbox 360','PS Vita').replace('Xbox LIVE','Ad Hoc')
            if group=='OPTION' and i==78:text=' '.join(text.split())
            add(group+'_'+str(i),letter(text,900))
    for n,row in enumerate(loc):add('TXT_'+str(n),letter(row[k],850))
    opts=read_texts(cpk.read('PAC/'+lang+'/FIX/LONG2_OPTION.BIN'))
    for i in (10,7,8,11,9,66,67,68,69,74,93,94,96,97,95,130,131,132,104):
        pieces=opts[i].strip().replace('\u3000',' ').replace('\n',' ').split()
        lines=[]
        for word in pieces:
            if lines and letter(lines[-1]+' '+word).width<435:lines[-1]+=' '+word
            else:lines.append(word)
        for j in range(4):add('HELP_'+str(i)+'_'+str(j),letter(lines[j],445) if j<len(lines) else Image.new('RGBA',(1,1)))
    _,b=load_ui(cpk,'UIOPT_SET',lang)
    for i in [4,6,15,16,17,18,19,20]:add('SET_'+str(i),b[i].pixels())
    for i,typ in enumerate(['cross','circle','square','triangle']):add('PAD_'+str(i),_face(typ))
    key=load_ui(cpk,'UICMN_WINDOW',lang)[1][8].pixels()
    key=ImageChops.multiply(key,Image.new('RGBA',key.size,(255,239,0,255)))
    for i in range(4):add('ARROW_'+str(i),key.rotate(90*i))
    _,net=load_ui(cpk,'UIVNT_TOP',lang)
    add('AD_LOGO',_logos(net,_Font(cpk,"PAC/CMN/CMN/RPRO_EB_FUCHI64_ALPHA"),LABELS[lang][1])[0])
    atlas=Image.new('RGBA',(2048,2048));cells=[None]*len(entries)
    x=y=h=0
    for i,(_,im) in sorted(enumerate(entries),key=lambda obj:-obj[1][1].height):
        w,r=im.size
        if x+w+2>atlas.width:x=0;y+=h+2;h=0
        assert y+r<=atlas.height,(lang,x,y,r)
        atlas.paste(im,(x,y))
        cells[i]=(x,y,w,r);x+=w+2;h=max(h,r)
    height=(y+h+7)&~7
    if not k:
        keys=',\n'.join('    UI_'+name+'='+str(i) for i,(name,_) in enumerate(entries))
        (ROOT/'vita/pal_keys.h').write_text('enum {\n'+keys+',\n    UI_COUNT='+str(len(cells))+'\n};\n','ascii')
    with (out/('panels%d.bin'%k)).open('wb') as f:
        f.write(struct.pack('<4sIII',b'PNL1',2048,height,len(cells)))
        for row in cells:f.write(struct.pack('<4H',*row))
        f.write(atlas.crop((0,0,2048,height)).tobytes())
    print(lang,height,len(cells),flush=True)
if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('cpk',type=Path)
    cpk=Cpk(args.parse_args().cpk)
    out=ROOT/'build/data'
    letter=native_font(cpk)
    for lang in LANG:build(cpk,out,lang,letter)
