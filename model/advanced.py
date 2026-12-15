"""Historical team efficiency, based strictly on completed earlier game dates."""
from pathlib import Path
import pandas as pd
import numpy as np
BASE='https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{}.csv.gz'
COLS=['game_id','season_type','posteam','defteam','play_type','epa','qb_dropback','yardline_100']
NAMES=['off_epa','def_epa_allowed','off_success','def_success_allowed','dropback_epa','redzone_epa']
def summarize(p):
    p=p.loc[(p.season_type=='REG') & p.play_type.isin(['run','pass']) & p.epa.notna()].copy()
    p['success']=(p.epa>0).astype(float)
    p['passing']=p.epa.where(p.qb_dropback==1)
    p['redzone']=p.epa.where(p.yardline_100<=20)
    o=p.groupby(['game_id','posteam']).agg(off_epa=('epa','mean'),off_success=('success','mean'),dropback_epa=('passing','mean'),redzone_epa=('redzone','mean'))
    d=p.groupby(['game_id','defteam']).agg(def_epa_allowed=('epa','mean'),def_success_allowed=('success','mean'))
    o.index.names=d.index.names=['game_id','team']
    return o.join(d,how='outer')[NAMES]
def load(seasons,cache,refresh=False):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True); frames=[]
    for year in seasons:
        path=cache/f'efficiency_{year}.csv'
        if refresh or not path.exists() or year==max(seasons):
            print(f'Downloading play-by-play for {year}...',flush=True)
            frame=summarize(pd.read_csv(BASE.format(year),usecols=COLS,compression='gzip'))
            frame.to_csv(path)
        frames.append(pd.read_csv(path))
    df=pd.concat(frames,ignore_index=True).drop_duplicates(['game_id','team'])
    return {(str(r.game_id),r.team):np.array([getattr(r,k) for k in NAMES],float) for r in df.itertuples()}
