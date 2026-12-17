"""Parse the GM Lab league markdown into plain Python structures (PRIVATE/ingest-time only)."""
import re, json, sys, collections

def parse(path):
    L = open(path, encoding='utf-8').read().split('\n')
    out = {'standings': {}, 'players': [], 'rosters': {}, 'injuries': [], 'games': [], 'transactions': [], 'playoffs': []}
    sec = None; sub = None
    i = 0
    while i < len(L):
        ln = L[i]
        if ln.startswith('## '): sec = ln[3:].strip(); sub = None
        elif ln.startswith('### '): sub = ln[4:].strip()
        elif sec == 'Standings' and ln.startswith('|') and not ln.startswith('| #') and not ln.startswith('|---'):
            c = [x.strip() for x in ln.strip('|').split('|')]
            out['standings'][c[1].replace(' (user)', '')] = dict(conf=sub, rank=int(c[0]), W=int(c[2]), L=int(c[3]), PPG=float(c[5]), OPP=float(c[6]), pace=float(c[11]))
        elif sec and sec.startswith('Player stats') and ln.startswith('|') and not ln.startswith('| Player') and not ln.startswith('|---'):
            c = [x.strip() for x in ln.strip('|').split('|')]
            def f(x):
                try: return float(x)
                except: return None
            out['players'].append(dict(name=c[0], team=c[1], pos=c[2], gp=int(c[3]), mpg=f(c[4]), pts=f(c[5]), reb=f(c[6]), ast=f(c[7]), stl=f(c[8]), blk=f(c[9]), tov=f(c[10]), fg=f(c[11]), tp=f(c[12]), ft=f(c[13]), ts=f(c[14]), usg=f(c[15]), ortg=f(c[16]), drtg=f(c[17]), out=int(c[18]) if c[18] else 0))
        elif sec == 'Rosters' and ln.startswith('**'):
            m = re.match(r'\*\*(.+?) \((\w+)\)\*\*: (.*)$', ln)
            abbr = m.group(2); lst = []
            for part in re.split(r', (?=[^,]+? (?:PG|SG|SF|PF|C|G|F) \d+)', m.group(3)):
                mm = re.match(r'(.+?) (PG|SG|SF|PF|C|G|F) (\d+)(?: \[OUT (\d+)\])?$', part.strip())
                if mm: lst.append(dict(name=mm.group(1), pos=mm.group(2), ovr=int(mm.group(3)), out=int(mm.group(4) or 0)))
                else: lst.append(dict(unparsed=part))
            out['rosters'][abbr] = dict(team=m.group(1), players=lst)
        elif sec == 'Current injuries' and ln.startswith('|') and not ln.startswith('| Player') and not ln.startswith('|---'):
            c = [x.strip() for x in ln.strip('|').split('|')]; out['injuries'].append((c[0], c[1], int(c[2])))
        elif sec == 'Playoffs' and ln.startswith('- '): out['playoffs'].append(ln[2:])
        elif sec == 'Transactions and awards' and ln.startswith('- '): out['transactions'].append(ln[2:])
        elif sec == 'Every game and box score':
            m = re.match(r'^(\w{3} \w{3} \d+) (\w{2,3}) (\d+), (\w{2,3}) \(home\) (\d+)$', ln)
            if m:
                g = dict(date=m.group(1), away=m.group(2), asc=int(m.group(3)), home=m.group(4), hsc=int(m.group(5)), box={})
                for k in (1, 2):
                    b = L[i + k].strip(); tm, rest = b.split(': ', 1)
                    g['box'][tm] = rest
                out['games'].append(g); i += 2
        i += 1
    return out

if __name__ == '__main__':
    d = parse(sys.argv[1])
    print({k: (len(v)) for k, v in d.items()})
