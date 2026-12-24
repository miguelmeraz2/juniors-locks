import sys, pathlib, datetime as dt, json, subprocess
import numpy as np
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'model'))
from cfb_research import features, forecast_state
rng=np.random.default_rng(42); games=[]
for year in range(2022,2027):
    for week in range(12):
        date=(dt.date(year,9,1)+dt.timedelta(days=7*week)).isoformat()
        for h,a in rng.permutation(32).reshape(-1,2):
            h,a=int(h),int(a)
            games.append(dict(id=len(games),date=date,season=year,home=f'School {h}',away=f'School {a}',home_id=h,away_id=a,home_conf='A' if h<16 else 'B',away_conf='A' if a<16 else 'B',hp=int(rng.integers(10,50)),ap=int(rng.integers(10,50)),neutral=bool(week%4==0)))
played=[dict(g,home_fbs=True,away_fbs=True) for g in games]
for year in range(2022,2027):  # one win a season against an FCS team, which only the scoring ratings see
    for t in range(0,32,2): played.append(dict(id=len(played),date=dt.date(year,9,3).isoformat(),season=year,home_id=t,away_id=900+t,hp=45,ap=10,neutral=False,home_fbs=True,away_fbs=False))
z=forecast_state(games,played); assert z and len(z['mean'])==36 and len(z['teams'])==32 and all(len(t['ratings'])==2 for t in z['teams'])
h,a=z['teams'][:2]; date=(dt.date.fromisoformat(games[-1]['date'])+dt.timedelta(days=6)).isoformat()
for neutral in (False,True):
    g=dict(id=999999,date=date,season=2026,home=h['team'],away=a['team'],home_id=int(h['team_id']),away_id=int(a['team_id']),home_conf=h['conference'],away_conf=a['conference'],hp=30,ap=20,neutral=neutral)
    x=np.array(features(games+[g])[-1][2]); x=np.r_[x,h['ratings'],a['ratings']]; expected=np.asarray(z['coef'])@((x-z['mean'])/z['scale'])+z['intercept']
    source=__import__('re').split(r"""\nfunction boot\(\)""",(pathlib.Path(__file__).resolve().parents[1]/'slate.js').read_text())[0]
    payload=dict(date=date+'T20:00:00Z',seasonType=2,seasonYear=2026,venueKnown=True,neutral=neutral,home=dict(team=dict(id=h['team_id'],location=h['team'])),away=dict(team=dict(id=a['team_id'],location=a['team'])))
    js=source+'\nconst g='+json.dumps(payload)+',m='+json.dumps(dict(forecast_state=z,latest_completed_game=games[-1]['date']))+'; const f=cfbForecast(g,m); if(!f)throw Error("missing forecast"); console.log(JSON.stringify(f)); if(cfbForecast({...g,venueKnown:false},m)||cfbForecast({...g,seasonType:1},m)||cfbForecast({...g,cached:true},m))throw Error("guard failed"); const late=new Date(Date.parse(g.date)+20*864e5).toISOString(); if(cfbForecast({...g,date:late},m)||!cfbForecast({...g,seasonType:3,date:late},m))throw Error("postseason horizon guard failed");'
    out=json.loads(subprocess.check_output(['node','-e',js],text=True)); assert np.allclose([out['home_score']-out['away_score'],out['home_score']+out['away_score']],expected)
    # v0.21.10: the Python twin used by cfb_picks.py gives the same numbers.
    import cfb_picks; py=cfb_picks.model_forecast(z,h['team_id'],a['team_id'],neutral,date+'T20:00:00Z'); assert np.allclose([py['home_margin'],py['total']],expected,atol=1e-3)
print('Synthetic Python/JavaScript feature and prediction parity passed; neutral and non-neutral, missing venue/preseason/cache guards and the 45-day postseason horizon passed.')
