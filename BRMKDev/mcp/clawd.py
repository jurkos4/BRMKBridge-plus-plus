"""Clawd as squares, for the panel and for the README's pictures: no packages needed"""
ORANGE = '#d97757'
HUES = {'o': ORANGE, 'k': '#141413', 'w': '#f6f4ee', 'r': '#d8342c', 'p': '#f08f86', 'b': '#7cc4f0', 'y': '#f2c94c', 'g': '#6fbf5b', 's': '#8c8a82', 'd': '#a64f34', 'c': '#57606a', 'm': '#8c959f'}
# what is drawn over him, at (column, row) of his body: his eyes are normally at columns 4 and 10, rows 1 and 2. '_' = back to orange
HAPPY = [(3, 1, ['.k.', 'k.k']), (9, 1, ['.k.', 'k.k'])]
MOODS = {
    'hello':   HAPPY + [(6, 4, ['k.k', '.k.'])],                                                                                             # waves
    'swarm':   [(3, 0, ['kk...', '..k..']), (10, 0, ['.kk', 'k..']), (4, 2, ['k']), (10, 2, ['k']), (5, 4, ['kwkwk']), (2, -2, ['r..', 'rr.']), (11, -2, ['.r', 'rr'])],          # up to no good
    'players': [(4, 1, ['k', 'k']), (10, 1, ['k', 'k']), (5, 3, ['kkkkk', 'krrrk', '.kkk.']), (1, -2, ['.sssssssssss.', 's...........s', 's...........s', 'k...........k', 'k...........k'])],          # thrilled, headset on
    'sides':   [(3, 1, ['kkk', 'wwk']), (9, 1, ['kkk', 'wwk']), (6, 4, ['kkk']), (15, -2, ['.sss.', 'sbbbs', 'sbwbs', 'sbbbs', '.sss.', '..d..'])],          # suspicious
    'film':    [(4, 1, ['k', 'k']), (5, 4, ['k..', '.kk']), (9, -3, ['..mmmmm.....', '..m...m.....', 'cccccccccc.m', 'crcmmmmccbmm', 'ccccccccccwm', 'cccccccccc.m'])],          # a TV camera on his shoulder, recording
    'flight':  [(3, 0, ['.k', 'k.']), (10, 0, ['k.', '.k']), (4, 2, ['k']), (10, 2, ['k']), (6, 4, ['.k.', 'k.k']), (4, 3, ['b', 'b']), (10, 3, ['b'])],          # sad
    'camera':  [(3, 1, ['www', 'wkw', 'www']), (9, 1, ['www', 'wkw', 'www']), (6, 4, ['.k.', 'krk'])],                                     # amazed
    'graph':   [(2, 1, ['kkkkk.kkkkk', 'kwwwkkkwwwk', 'kwkwk.kwkwk', 'kkkkk.kkkkk']), (7, 5, ['k'])],                                         # concentrated, glasses
    'address': [(4, 2, ['k', 'k']), (10, 2, ['k', 'k']), (9, 0, ['kkk']), (10, 3, ['k']), (7, 5, ['k']), (14, -5, ['.yy.', 'y..y', '..y.', '....', '..y.'])],          # curious
    'mouse':   [(3, 0, ['k..', '.kk', 'k..']), (9, 0, ['..k', 'kk.', '..k']), (3, 3, ['ppp']), (9, 3, ['ppp']), (6, 4, ['k.k', '.k.']), (14, -1, ['.b', 'bb', 'bb'])],          # ashamed
    'queue':   [(3, 2, ['kkk']), (9, 2, ['kkk']), (7, 4, ['k']), (13, -3, ['www', '.w.', 'www']), (17, -6, ['wwww', '..w.', '.w..', 'wwww'])],          # bored to sleep
    'memory':  [(3, 1, ['www', 'wkw', 'www']), (9, 1, ['www', 'wkw', 'www']), (4, 4, ['k.k.k.k', '.k.k.k.']), (1, -2, ['b']), (13, -2, ['b']), (15, 0, ['b'])],          # scared
    'undo':    [(3, 1, ['k.k', '.k.']), (9, 1, ['k.k', '.k.']), (6, 4, ['k.k', '.k.']), (15, 0, ['.ww.', 'wwww', '.ww.']), (19, -2, ['ww', 'ww'])],          # phew
    'import':  HAPPY + [(5, 3, ['kkkkk', 'krrrk', 'kpppk', '.kkk.']), (-3, 3, ['.w', 'ww'])],                                              # hungry
    'mods':    [(2, 1, ['kkkkkkkkkkk', 'kwkkk.kwkkk', '.kkk...kkk.']), (7, 4, ['..k', 'kk.']), (15, -3, ['.....g', '....gg', 'g..gg.', 'gggg..', '.gg...'])],          # cool
    'idle':    [(4, 1, ['k', 'k']), (10, 1, ['k', 'k']), (6, 4, ['k.k', '.k.'])],
    'blink':   [(3, 2, ['kkk']), (9, 2, ['kkk']), (6, 4, ['k.k', '.k.'])],
    'work':    [(4, 1, ['k', 'k']), (10, 1, ['k', 'k']), (7, 3, ['k']), (3, 5, ['mmmmmmmmm', 'mcccwcccm', 'mmmmmmmmm'])],          # at a laptop
    'pause':   HAPPY + [(6, 4, ['kkk']), (14, 0, ['.w.', 'w..', '...', 'bbb.', 'bbbb', 'bbb.'])],          # a cup of coffee
    'stop':    [(3, 0, ['kk.', '..k']), (9, 0, ['.kk', 'k..']), (4, 2, ['k']), (10, 2, ['k']), (6, 4, ['kkk']), (14, -4, ['.rrr.', 'rrrrr', 'rwwwr', 'rrrrr', '.rrr.', '..m..', '..m..', '..m..'])],          # holds up the sign
}
ARMS = {'hello': (0, 3), 'swarm': (0, 0), 'players': (0, 0), 'camera': (0, 0), 'memory': (0, 0), 'undo': (4, 4), 'flight': (4, 4), 'queue': (4, 4), 'sides': (3, 2), 'mods': (4, 2), 'pause': (4, 2), 'stop': (4, 2)}          # rows of his left and right hand


def pixels(mood, mute='#8c959f', swing=0):
    """{(column, row): colour} in a field of 25 x 15; mute = for grey things beside him; swing: 1 moves his hands the other way"""
    L, R = ARMS.get(mood, (3, 3)); body = {}
    if swing: L, R = (L + 1 if L < 4 else 3), (R - 1 if R else 1)
    for y in range(9):
        for x in range(15):
            if (2 <= x <= 12 and y < 7 and not (x in (2, 12) and y in (0, 6))) or (y > 6 and x in (3, 5, 9, 11)): body[x, y] = '#e58c6d' if y == 0 else '#c4664a' if y in (6, 8) else ORANGE          # light from above
    for x, x2, y in ((0, 1, L), (14, 13, R)):
        for k in (0, 1): body[x, y + k] = ORANGE; body[x2, min(max(y + k, 3), 4)] = ORANGE
    for x in (3, 11): body[x, 3] = HUES['p']          # rosy cheeks
    face = set(body)
    for x, y, rows in MOODS[mood]:
        for b, r in enumerate(rows):
            for a, c in enumerate(r):
                if c != '.': body[x + a, y + b] = mute if c in 'kws' and (x + a, y + b) not in face else HUES[c]          # what is beside him must show on white and on black
    return {(x + 4, y + 6): c for (x, y), c in body.items()}
