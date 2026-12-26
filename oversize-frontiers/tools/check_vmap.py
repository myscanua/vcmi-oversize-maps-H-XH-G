#!/usr/bin/env python3
"""Read-only audit of an exported VCMI land .vmap. Python 3.9+, no third-party packages.

Models eight adjacent tiles, object masks, allowed town/portal approach directions,
and movement after interactions. Does not emulate battles, spells, AI or the engine's
complete pathfinder. Treat a failure as a map to inspect or reroll, not proof of a bug.
"""
import argparse,collections as C,json,pathlib,re,sys,zipfile
OFF=[(dx,dy) for dy in (-1,0,1) for dx in (-1,0,1) if dx or dy]
REMOVABLE={'resource','monster','treasureChest','artifact','randomArtifact','randomMinorArtifact',
 'randomMajorArtifact','randomTreasureArtifact','randomRelic','randomArtifactMinor','randomArtifactMajor','randomArtifactTreasure','randomArtifactRelic','campfire','randomResource','spellScroll',
 'pandorasBox','pandoraBox','seaChest','flotsam','bottle','shipwreckSurvivor'}
MINES=('sawmill','orePit','sulfurDune','crystalCavern','alchemistLab','gemPond')
# These are observed fatal generation errors that may be present even when .vmap has been saved.
FATAL=re.compile(r'Modificator .*exception|Failed to fill zone|Failed to connect nearby object|There is no .*onolith|No mine for resource|Failed to place town with free exit',re.I)
class AuditFailure(Exception):pass
def require(condition,reason):
 if not condition:raise AuditFailure(str(reason))
def extract(val):
 return json.loads(re.sub(rb'(?m)^[ \t]*//[^\n]*',b'',val))
def check(f,rare,log=None):
 with zipfile.ZipFile(f) as z:
  targets=('header.json','surface_terrain.json','objects.json')
  for name in targets:
   if z.getinfo(name).file_size>100*1024*1024: raise ValueError('Unexpectedly large map member: '+name)
  h=extract(z.read('header.json')); grid=extract(z.read('surface_terrain.json')); objs=extract(z.read('objects.json'))
  if set(h.get('mapLevels',{}))!={'surface'}: raise ValueError('Only surface-only VCMI .vmap is supported')
 layer=h['mapLevels']['surface']
 width,height=layer['width'],layer['height']
 if (type(width) is not int or type(height) is not int or
     not 1<=width<=1024 or not 1<=height<=1024 or
     len(grid)!=height or not all(len(row)==width for row in grid)):
  raise ValueError('Map dimensions do not match the surface terrain grid')
 if not h.get('players'):raise ValueError('No player slots in map header')
 n=width*height
 def loc(x,y):return y*width+x if 0<=x<width and 0<=y<height else -1
 geom=bytearray(n); occupied=bytearray(n); threat=bytearray(n)
 town={}; portals=C.defaultdict(list); repairs=set(); persistent=set(); mines=[]; rare_count=C.Counter()
 for y,row in enumerate(grid):
  for x,c in enumerate(row):
   if c.startswith(('wt','rk')):geom[loc(x,y)]=1
 for o in objs:
  at=o.get('template',{}); typ=o['type']; owner=o.get('options',{}).get('owner')
  if typ=='mine':rare_count[o['subtype']]+=1
  mask=at.get('mask',[])
  for dy,row in enumerate(reversed(mask)):
   for dx,c in enumerate(reversed(row)):
    x,y=o['x']-dx,o['y']-dy; k=loc(x,y)
    if k<0:continue
    if c in 'BH':geom[k]=1
    if c not in 'AT':continue
    occupied[k]=1
    dirs=at.get('visitableFrom',['+++','+-+','+++'])
    vv=(k,tuple(loc(x+u,y+v) for u,v in OFF if dirs[v+1][u+1]=='+'))
    if typ=='town' and owner in h['players']:
     main=h['players'][owner].get('mainTown',{})
     if k==loc(main.get('x',-1),main.get('y',-1)):
      require(owner not in town,('duplicate main town',owner))
      town[owner]=vv
    if typ=='mine':mines.append((o['subtype'],vv))
    if typ=='monolithTwoWay':portals[o['subtype']].append(vv)
    if typ=='monster':
     for xx,yy in [(0,0),*OFF]:
      a=loc(x+xx,y+yy)
      if a>=0:threat[a]=1
    (repairs if typ in REMOVABLE else persistent).add(k)
 require(len(town)==len(h['players']),"len(town)==len(h['players'])")
 require(all(rare_count[m]>=len(town) for m in (MINES if rare else MINES[:2])),rare_count)
 require(all(len(a)>=2 for a in portals.values()),portals)
 bulk=bytearray(geom[i] or occupied[i] for i in range(n))
 for a in repairs-persistent:
  if not geom[a]:bulk[a]=0
 def steps(a):
  x,y=a%width,a//width
  return (b for u,v in OFF if (b:=loc(x+u,y+v))>=0)
 def valid(approaches,blocked):return [x for x in approaches if x>=0 and not blocked[x]]
 def fill(src,blocked,jumps,limit=None):
  visited=set(src); q=list(visited)
  for a in q:
   for b in [*steps(a),*jumps.get(a,())]:
    if b not in visited and not blocked[b]:q.append(b);visited.add(b)
   if limit is not None and len(visited)>=limit:break
  return visited
 strict=bytearray(geom[i] or occupied[i] or threat[i] for i in range(n))
 measurements=[]
 for owner,(a,approaches) in town.items():
  main=h['players'][owner]['mainTown']
  require((a==loc(main['x'],main['y'])) and main['generateHero'],"(a==loc(main['x'],main['y'])) and main['generateHero']")
  initial=valid(approaches,strict)
  require(initial,('no safe first step',owner,a))
  reachable=fill(initial,strict,{},25)
  require(len(reachable)>=10,('immediate exit pocket',owner,len(reachable)))
  measurements.append(len(reachable))
 jumps=C.defaultdict(set)
 for group in portals.values():
  approaches=[valid(ls,bulk) for _,ls in group]
  for i,near in enumerate(approaches):
   remote={x for pos,tiles in enumerate(approaches) if pos!=i for x in tiles}
   for a in near:jumps[a].update(remote)
 all_start=[valid(ls,bulk) for _,ls in town.values()]
 require(all(all_start),'all(all_start)')
 reachable=fill(all_start[0],bulk,jumps)
 bad_starts=[owner for owner in town if not set(valid(town[owner][1],bulk))&reachable]
 require(not bad_starts,('unconnected starts after interactions',bad_starts))
 map_mines=C.Counter(sub for sub,(_,ls) in mines if set(valid(ls,bulk))&reachable)
 unreachable_mines=[(sub,[k%width,k//width]) for sub,(k,ls) in mines if not set(valid(ls,bulk))&reachable]
 if rare:
  missing={m:len(town)-map_mines[m] for m in MINES if map_mines[m]<len(town)}
  require(not missing,('not enough reachable mines by type',missing, unreachable_mines))
 fatal=[]
 if log is not None:
  if log.stat().st_size>64*1024*1024: raise ValueError('Unexpectedly large log')
  fatal=[line.strip() for line in log.read_text(errors='replace').splitlines() if FATAL.search(line)]
 culled=[line for line in fatal if re.search(r'Failed to connect nearby object (?:core\.)?restypes\.[0-6] at ',line)]
 hard=[line for line in fatal if line not in culled]
 require(not hard,hard[:4])
 return {'starts':len(town),'minLocalFree':min(measurements),'minRare':min(rare_count[m] for m in MINES[2:]),'portalGroups':len(portals),'townsConnected':True,'reachableMines':dict(map_mines),'unreachableMines':unreachable_mines,'fatalRmgDiagnostics':0 if log is not None else None,'portalApproachesWithoutOpenNeighbor':sum(not valid(ls,bulk) for g in portals.values() for _,ls in g),'optionalResourcePilesCulled':len(culled)}

if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('map',type=pathlib.Path,help='VCMI surface .vmap file')
 ap.add_argument('--oversize',action='store_true',help='also require the four rare mine types per participant')
 ap.add_argument('--log',type=pathlib.Path,help='optional VCMI_RMG_log.txt from this map generation')
 args=ap.parse_args()
 try:
  if args.map.suffix.lower()!='.vmap': raise ValueError('Expecting .vmap, not .h3m nor a save')
  result=check(args.map,args.oversize,args.log)
 except AuditFailure as e:
  print(json.dumps({'status':'inspect or reroll','reason':str(e)},ensure_ascii=False))
  raise SystemExit(1)
 except (OSError,KeyError,ValueError,IndexError,TypeError,zipfile.BadZipFile) as e:
  print(json.dumps({'status':'unsupported or unreadable','reason':str(e)},ensure_ascii=False))
  raise SystemExit(2)
 print(json.dumps({'status':'passed static checks',**result},ensure_ascii=False,indent=2))
