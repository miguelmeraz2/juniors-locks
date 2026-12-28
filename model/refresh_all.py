"""Local refresh coordinator. No new forecasting logic; existing engines unchanged."""
import argparse, datetime as dt, fcntl, json, os, pathlib, shutil, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parent
STATE=pathlib.Path.home()/ 'Library'/'Application Support'/'Edge Analytics'/ 'v18'
JOBS={'nfl-team':('ensemble.py','nfl_results.json'), 'nfl-players':('nfl_players.py','nfl_players_results.json'), 'nfl-yards':('nfl_yards.py','nfl_yards_results.json'), 'nfl-player-forecast':('nfl_player_forecast.py','nfl_player_forecast_results.json'), 'nba-team':('nba.py','nba_results.json'), 'nba-players':('nba_players.py','nba_players_results.json'), 'nba-player-forecast':('nba_player_forecast.py','nba_player_forecast_results.json'), 'nba-injuries':('nba_injuries.py','nba_injuries_results.json'), 'nba-lineup-projections':('nba_next_forecast.py','nba_next_results.json'), 'nba-open-picks':('nba_open_paper.py','nba_open_results.json'), 'nba-early-picks':('nba_early_paper.py','nba_early_results.json'), 'cfb-team':('cfb.py','cfb_results.json'), 'cfb-players':('cfb_players.py','cfb_players_results.json'), 'cdl-team':('cdl.py','cdl_results.json'), 'cdl-paper':('cdl_paper_trade.py','cdl_paper_results.json'), 'laliga-team':('laliga.py','laliga_results.json'), 'epl-team':('epl.py','epl_results.json'), 'kalshi-prices':('kalshi_prices.py','kalshi_prices_results.json'), 'picks-daily':('daily_picks.py','daily_picks_results.json'), 'picks-cfb':('cfb_picks.py','cfb_picks_results.json'), 'picks-nba':('nba_picks.py','nba_picks_results.json'), 'picks-results':('game_results.py','game_results.json'), 'picks-mixed':('mixed_parlay.py','mixed_picks_results.json'), 'picks-data-check':('data_checks.py','data_health_results.json'), 'picks-recommend':('recommend.py','recommendations_results.json'), 'picks-tracker':('tracker.py','tracker_results.json'), 'picks-calls':('call_log.py','call_log_results.json'), 'picks-performance':('performance.py','performance_results.json')}
# Published files the NFL and college football picks read (Kalshi prices are downloaded live).
# v0.21.30: the pick record is one of them, so a bet already shown is kept instead of re-picked.
PICKS_INPUTS={'picks-daily':('nfl_results.json','nfl_players_results.json','nfl_yards_results.json','cdl_results.json','tracker_results.json'), 'picks-nba':('nba_injuries_results.json','nba_kalshi_backtest.json'), 'picks-cfb':('cfb_results.json','tracker_results.json')}
# v0.21.41: the pick record, the call log and the Performance page's numbers, in that order.
RECORD_JOBS=('picks-tracker','picks-calls','picks-performance')
# v0.21.53: extra files a job writes next to its main one (Rate my bet's list of every open bet),
# copied out of the staging folder once the main file passes its checks.
EXTRA_OUTPUTS={'picks-daily':('nfl_menu_results.json',), 'picks-nba':('nba_menu_results.json',), 'picks-cfb':('cfb_menu_results.json',)}
# Forecast jobs read the published player history of the same sport; they run after it in JOBS order.
FORECAST_JOBS={'nfl-player-forecast','nba-player-forecast'}
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def read(path):
    with path.open() as f: return json.load(f,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
def atomic(src,dest):
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
        tmp=pathlib.Path(f.name)
        with src.open('rb') as s: shutil.copyfileobj(s,f)
    try: os.replace(tmp,dest)
    finally: tmp.unlink(missing_ok=True)
def status_write(data):
    p=ROOT/'refresh_status.json'; t=p.with_suffix('.tmp'); t.write_text(json.dumps(data,indent=2)); t.replace(p)
def cutoff(d):
    """v0.21.44: how recent the data in a result is, for engines that don't say so themselves: the last
    recorded week or date, else when its prices were read, else when it was made."""
    cov=d.get('coverage')
    if isinstance(cov,list) and cov:
        c=cov[-1]
        if c.get('latest_date'): return c['latest_date']
        if c.get('latest_week'): return f"{c['season']} week {c['latest_week']}"
    return d.get('data_through') or d.get('kalshi_retrieved_at') or d['generated_at']
def failure_reason(exc,log,env):
    """v0.21.38: the engine's own last line instead of "CalledProcessError", without secrets or private folders."""
    if isinstance(exc,subprocess.TimeoutExpired): return 'Took longer than an hour and was stopped'
    if not isinstance(exc,subprocess.SubprocessError): return str(exc)
    lines=[x.strip() for x in log.read_text(errors='replace').splitlines() if x.strip()] if log.exists() else []
    text=lines[-1] if lines else type(exc).__name__
    for name in ('CFBD_API_KEY','CDL_CONTACT'):
        if env.get(name,'').strip(): text=text.replace(env[name].strip(),'***')
    return text.replace(str(pathlib.Path.home()),'~')[:300]
def player_keys(d,job):
    keys=set(); games=set(); excluded=0
    for p in d['players']:
        if job=='cfb-players' and (str(p['id']).startswith('-') or p['name'].strip().casefold()=='team'):
            excluded+=len(p['logs']); continue
        for r in p['logs']:
            k=(str(r['season']),str(r.get('game_id',r.get('week'))))
            keys.add((str(p['id']),*k)); games.add(k)
    return keys,games,excluded

def validate_forecast(d,job,old=None):
    if job=='nba-player-forecast':
        if not d.get('players') or not d.get('data_through'): raise ValueError('Empty NBA player forecast')
        missing=[k for k in d['targets'] if not (d['models'].get(k) or {}).get('residuals')]
        if missing: raise ValueError(f'Missing models/residuals: {missing}')
        if old and old.get('data_through') and d['data_through']<old['data_through']: raise ValueError('Data cutoff regressed')
        return {'data_through':d['data_through'],'active_players':len(d['players']),'models':d['evaluation']['chosen']}
    if not d.get('evaluation') or not d.get('profiles'): raise ValueError('Empty NFL player forecast')
    return {'profiles':len(d['profiles']),'metrics':[e['metric'] for e in d['evaluation']]}

def validate_cdl(d,old=None):
    if d.get('schema_version')!=1 or not d.get('data_through'): raise ValueError('Missing CDL data cutoff')
    if not d.get('teams') or not d.get('ratings') or not d.get('maps'): raise ValueError('Empty CDL team data')
    ev=d.get('evaluation') or {}
    if not ev.get('folds') or ev.get('chosen') not in (ev.get('pooled') or {}): raise ValueError('Missing CDL historical evaluation')
    p=d.get('params') or {}
    if any(not isinstance(p.get(k),(int,float)) for k in ('k','km','regress','scale','margin')): raise ValueError('Missing CDL model parameters')
    if old:
        if d['data_through']<old.get('data_through',''): raise ValueError('Data cutoff regressed')
        if d['maps']<old.get('maps',0): raise ValueError('Map count decreased; review source corrections manually')
    return {'data_through':d['data_through'],'matches':d['matches'],'maps':d['maps'],'model':ev['chosen'],'upcoming':len(d.get('upcoming',[]))}

def validate_picks(d):
    if d.get('schema_version')!=1 or not d.get('date') or not d.get('kalshi_retrieved_at'): raise ValueError('Missing daily picks metadata')
    if d.get('kalshi_errors') and not d.get('markets_seen'): raise ValueError('Kalshi download failed: '+str(d['kalshi_errors'])[:300])
    for lg in d.get('picks',[]):
        if not (0<lg['model_prob']<1 and 0<lg['ask']<1): raise ValueError('Probability or price out of range')
    return {'date':d['date'],'markets_seen':d['markets_seen'],'picks':len(d.get('picks',[])),'parlay_legs':len((d.get('parlay') or {}).get('legs',[]))}

def validate_tracker(d,old=None):
    # v0.21.10: the pick record is append-only; tracker.validate refuses lost or edited picks.
    import tracker
    tracker.validate(d,old)
    s=d['summary']['overall']
    return {'picks':len(d['ledger']),'new':d.get('added'),'settled':s['settled'],'won':s['won'],'lost':s['lost'],'open_moves':len(d.get('line_moves',[]))}

def validate_calls(d,old=None):
    # v0.21.41: every Best Pick, Lean and Pass; append-only like the pick record.
    import call_log
    call_log.validate(d,old)
    return {'games_and_props':len(d['log']),'new':d['saved'],'forecasts':len(d['forecasts'])}

def validate_performance(d):
    import performance  # v0.21.41: the Performance page's numbers, counted from the records above
    performance.validate(d)
    return d['headline']['record']

def validate_game_results(d,old=None):
    # v0.21.12: graded games are frozen; game_results.validate refuses changed or lost grades.
    import game_results
    game_results.validate(d,old)
    t=d['totals'].get('all',{})
    return {'games':len(d['games']),'new':d.get('added'),'hit':t.get('hit',0),'miss':t.get('miss',0),'push':t.get('push',0),'pending':t.get('pending',0),'errors':len(d.get('errors',[]))}

def validate(d,job,old=None):
    if job=='kalshi-prices':
        import kalshi_prices  # v0.21.38: Kalshi's game prices after its fee
        return kalshi_prices.validate(d)
    if not isinstance(d,dict) or not d.get('generated_at'): raise ValueError('Missing result metadata')
    if job=='picks-results': return validate_game_results(d,old)
    if job=='picks-tracker': return validate_tracker(d,old)
    if job=='picks-calls': return validate_calls(d,old)
    if job=='picks-performance': return validate_performance(d)
    if job=='nba-injuries':
        import nba_injuries  # v0.21.11: ESPN NBA injury report for the game cards
        return nba_injuries.validate(d)
    if job in ('picks-daily','picks-nba','picks-cfb','picks-mixed'): return validate_picks(d)
    if job=='picks-data-check':
        import data_checks  # v0.21.44: missing, stale or impossible data
        return data_checks.validate(d)
    if job=='picks-recommend':
        import recommend  # v0.21.39: Best Pick, Lean or Pass for every game
        return recommend.validate(d,old)
    if job=='cdl-team': return validate_cdl(d,old)
    if job in ('laliga-team','epl-team'):
        import soccer  # v0.21.16/17: La Liga and Premier League goals model + Kalshi prices
        return soccer.validate(d,old)
    if job=='cdl-paper':
        import cdl_paper_trade  # v0.21.13: frozen CDL paper trade vs Kalshi; scored matches are append-only
        return cdl_paper_trade.validate(d,old)
    if job=='nba-open-picks':
        import nba_open_paper  # v0.21.36: paper test of Kalshi's first NBA prices; looks are append-only
        return nba_open_paper.validate(d,old)
    if job=='nba-lineup-projections':
        import nba_next_forecast  # v0.21.42: each player's next game, with who is out
        return nba_next_forecast.validate(d,old)
    if job=='nba-early-picks':
        import nba_early_paper  # v0.21.42: paper test of player bets 8 hours before tip-off; looks are append-only
        return nba_early_paper.validate(d,old)
    if job=='nfl-yards':
        import nfl_yards  # NFL player projections from role, matchup and line data
        return nfl_yards.validate(d)
    if job in FORECAST_JOBS: return validate_forecast(d,job,old)
    if job.endswith('players'):
        players=d['players']; ids=set(); count=0; seasons={}
        if not players: raise ValueError('Empty player list')
        for p in players:
            if p['id'] in ids: raise ValueError('Duplicate player ID')
            ids.add(p['id']); keys=set()
            for r in p['logs']:
                k=(r['season'],r.get('game_id',r.get('week')))
                if k in keys: raise ValueError('Duplicate player record')
                keys.add(k); count+=1; seasons[str(r['season'])]=seasons.get(str(r['season']),0)+1
                if any(m not in r for m in d['metrics']): raise ValueError('Missing metric field')
        if count!=d['records']: raise ValueError('Record count mismatch')
        current,games,excluded=player_keys(d,job)
        if excluded and job=='cfb-players': raise ValueError('New CFB results contain team entries')
        prior_excluded=0; added=None; missing=0
        if old:
            prev,prev_games,prior_excluded=player_keys(old,job)
            missing=len(prev-current); added=len(current-prev)
            if prev_games-games: raise ValueError(f'Historical game/week coverage decreased: {len(prev_games-games)} missing identifiers')
            if missing: raise ValueError(f'Individual record coverage decreased: {missing} missing identifiers; {added} added; review source corrections manually')
        if job=='cfb-players':
            for c in d.get('coverage',[]):
                if c['games_with_offensive_stats']!=c['expected_games']: raise ValueError('Incomplete CFB offensive game coverage')
        return {'records':count,'profiles':len(ids),'coverage':d.get('coverage',[]),'previous_team_records_excluded':prior_excluded,'added_records':added,'missing_records':missing,'coverage_check':'individual identifiers'}
    if not d.get('latest_completed_game'): raise ValueError('Missing team data cutoff')
    if old and d['latest_completed_game']<old.get('latest_completed_game',''): raise ValueError('Data cutoff regressed')
    if job!='nfl-team':
        if not d.get('teams') or not d.get('games'): raise ValueError('Empty team data')
        if old and d['games']<old.get('games',0): raise ValueError('Game count decreased')
    elif not d.get('test_games'): raise ValueError('Missing historical evaluation')
    return {'data_through':d['latest_completed_game'],'games':d.get('games'),'historical_test_games':d.get('test_games')}
def audit_cfb(d):
    clean=dict(d,players=[p for p in d['players'] if not (str(p['id']).startswith('-') or p['name'].strip().casefold()=='team')])
    clean['records']=sum(len(p['logs']) for p in clean['players'])
    info=validate(clean,'cfb-players',d)
    return info

def main():
    p=argparse.ArgumentParser();p.add_argument('--sport',choices=['nfl','nba','cfb','cdl','laliga','epl','all'],default='all');p.add_argument('--only',choices=list(JOBS));p.add_argument('--offline',action='store_true');p.add_argument('--dry-run',action='store_true');p.add_argument('--audit',action='store_true');a=p.parse_args()
    jobs=[j for j in JOBS if (a.sport=='all' or j.startswith(a.sport+'-') or (j=='picks-cfb' and a.sport=='cfb') or (j=='picks-daily' and a.sport in ('nfl','cdl')) or (j=='picks-nba' and a.sport=='nba') or j in ('picks-results','picks-mixed','picks-data-check','picks-recommend',*RECORD_JOBS)) and (not a.only or j==a.only)]
    # v0.21.10: any picks refresh also updates the Pick tracker, so every published pick gets recorded.
    # (The cloud quick run already lists picks-tracker as its own job, so it is not added twice there.)
    if a.only and a.only.startswith('picks-') and not a.offline and not os.environ.get('GITHUB_ACTIONS'):
        if a.only not in ('picks-results',*RECORD_JOBS): jobs.append('picks-results')  # v0.21.12: save pregame predictions, grade finished games
        if a.only not in ('picks-mixed',*RECORD_JOBS): jobs.append('picks-mixed')  # v0.21.33: reads the predictions saved just above
        if a.only not in ('picks-data-check',*RECORD_JOBS): jobs.append('picks-data-check')  # v0.21.44: checks everything saved above; the next job reads it
        if a.only not in ('picks-recommend',*RECORD_JOBS): jobs.append('picks-recommend')  # v0.21.38: one result per game, from everything saved above
        jobs+=[j for j in RECORD_JOBS if j not in jobs]
    if a.audit:
        failed=False
        for job in jobs:
            try:
                d=read(ROOT/JOBS[job][1]); print(job,validate(d,job) if job!='cfb-players' else audit_cfb(d),flush=True)
            except Exception as e: print(job,'FAILED',e);failed=True
        return int(failed)
    if a.dry_run: print('Planned:',', '.join(jobs));return 0
    STATE.mkdir(parents=True,exist_ok=True,mode=0o700); os.chmod(STATE,0o700)
    with (STATE/'refresh.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: print('Another unified refresh is running');return 2
        status=read(ROOT/'refresh_status.json') if (ROOT/'refresh_status.json').exists() else {'jobs':{}}
        status['started_at']=now(); status['finished_at']=None; status_write(status)
        stamp=dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f'); run=STATE/'runs'/stamp;run.mkdir(parents=True,mode=0o700)
        env=os.environ.copy(); keyfile=STATE/'cfbd.key'
        if not env.get('CFBD_API_KEY') and keyfile.exists():
            if keyfile.stat().st_mode & 0o077: raise ValueError('CFBD key file permissions must be 600')
            env['CFBD_API_KEY']=keyfile.read_text().strip()
        failed=False
        for job in jobs:
            script,filename=JOBS[job]; dest=ROOT/filename; entry=status['jobs'].setdefault(job,{});entry.update(state='running',attempted_at=now());status_write(status)
            print('Refreshing',job,flush=True)
            try:
                if a.offline and job == 'nfl-team': raise ValueError('Existing engine has no offline mode')
                if job.startswith('cfb') and not a.offline and not env.get('CFBD_API_KEY'): raise ValueError('CFBD key not configured; run bash configure_cfb.command')
                if job=='cdl-team' and not a.offline and not env.get('CDL_CONTACT') and not (STATE/'cdl_contact.txt').exists(): raise ValueError('Liquipedia contact not configured; run bash configure_cdl.command')
                with tempfile.TemporaryDirectory(dir=run) as temp:
                    stage=pathlib.Path(temp)
                    for f in ROOT.glob('*.py'): shutil.copy2(f,stage/f.name)
                    for name in ('context_records.csv','prospective_v07.json','cdl_sources.json','cdl_aliases.csv'):
                        if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    for name in PICKS_INPUTS.get(job,()):
                        if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    if job=='picks-results':
                        # v0.21.12: pregame predictions from the model and picks files; the archive itself.
                        for f in list(ROOT.glob('*picks*_results.json'))+[ROOT/'nfl_results.json',ROOT/'game_results.json']:
                            if f.exists(): shutil.copy2(f,stage/f.name)
                    if job=='picks-mixed':
                        # v0.21.33: our saved picks, the confidence cutoffs, and today's parlay if one is already up.
                        # v0.21.54: and every sport's bets, for Today's parlay and the soccer and CDL ones.
                        for name in ('game_results.json','confidence.json','mixed_picks_results.json','daily_picks_results.json','nba_picks_results.json','cfb_picks_results.json','epl_results.json','laliga_results.json','cdl_results.json'):
                            if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    if job=='picks-data-check':
                        import data_checks
                        for name in [n+'_results.json' for n in data_checks.FILES]+['refresh_status.json']:
                            if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    if job=='picks-recommend':
                        for f in list(ROOT.glob('*picks*_results.json'))+[ROOT/n for n in ('game_results.json','confidence.json','laliga_results.json','epl_results.json','cdl_results.json','data_health_results.json','recommendations_results.json')]:
                            if f.exists(): shutil.copy2(f,stage/f.name)
                    if job=='picks-tracker':
                        # v0.21.10: reads every published picks file and the existing pick record (v0.21.28: soccer and CDL match picks too).
                        for f in list(ROOT.glob('*picks*_results.json'))+[ROOT/n for n in ('tracker_results.json','recommendations_results.json','laliga_results.json','epl_results.json','cdl_results.json')]:
                            if f.exists(): shutil.copy2(f,stage/f.name)
                    if job=='picks-calls':
                        for name in ('recommendations_results.json','game_results.json','call_log_results.json'):
                            if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    if job=='picks-performance':
                        for name in ('tracker_results.json','call_log_results.json','game_results.json','nba_open_results.json','nba_early_results.json','cdl_paper_results.json','benchmarks.json'):
                            if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    if job=='cdl-paper' and (ROOT/'cdl_paper_results.json').exists():
                        # v0.21.13: the existing ledger; already-scored matches are kept as they are.
                        shutil.copy2(ROOT/'cdl_paper_results.json',stage/'cdl_paper_results.json')
                    if job=='nba-open-picks' and (ROOT/'nba_open_results.json').exists():
                        # v0.21.36: the existing ledger; a game already looked at is kept as it is.
                        shutil.copy2(ROOT/'nba_open_results.json',stage/'nba_open_results.json')
                    if job=='nba-early-picks':
                        # v0.21.42: the existing ledger, and the projections made just before.
                        for name in ('nba_early_results.json','nba_next_results.json'):
                            if (ROOT/name).exists(): shutil.copy2(ROOT/name,stage/name)
                    if job=='nba-injuries' and a.offline and (ROOT/'nba_injuries_results.json').exists():
                        shutil.copy2(ROOT/'nba_injuries_results.json',stage/'nba_injuries_results.json')
                    if job in FORECAST_JOBS:
                        source=JOBS[job.replace('-forecast','s')][1]
                        if not (ROOT/source).exists(): raise ValueError(f'{source} missing; refresh {job.replace("-forecast","s")} first')
                        shutil.copy2(ROOT/source,stage/source)
                        if job=='nfl-player-forecast' and (ROOT/'nfl_yards_results.json').exists():
                            shutil.copy2(ROOT/'nfl_yards_results.json',stage/'nfl_yards_results.json')
                    # Shared validated provider caches; outputs remain staged until checks pass.
                    (ROOT/'cache').mkdir(exist_ok=True); (stage/'cache').symlink_to(ROOT/'cache',target_is_directory=True)
                    args=[sys.executable,str(stage/script)]+(['--offline'] if a.offline else [])
                    with (run/(job+'.log')).open('w') as log:
                        subprocess.run(args,cwd=stage,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=3600)
                    result=read(stage/filename); old=read(dest) if dest.exists() else None; info=validate(result,job,old); info.setdefault('data_through',cutoff(result))
                    if dest.exists(): shutil.copy2(dest,run/filename)
                    if job=='nfl-team' and (stage/'prospective_v07.json').exists():
                        archive=ROOT/'prospective_v07.json'
                        if archive.exists(): shutil.copy2(archive,run/archive.name)
                        atomic(stage/archive.name,archive)
                    atomic(stage/filename,dest)
                    for extra in EXTRA_OUTPUTS.get(job,()):
                        if (stage/extra).exists(): atomic(stage/extra,ROOT/extra)
                    entry.update(state='completed',last_success=now(),summary=info,error=None)
                    if job=='cdl-team' and not a.offline:
                        # v0.21.6: team logos for the CDL page; never fails the refresh (badges are shown instead).
                        try:
                            with (run/'cdl-logos.log').open('w') as llog:
                                subprocess.run([sys.executable,str(ROOT/'cdl_logos.py')],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=llog,stderr=subprocess.STDOUT,check=True,timeout=900)
                            print('CDL logos updated',flush=True)
                        except Exception as e: print('CDL logos skipped (team badges shown instead):',type(e).__name__,flush=True)
            except Exception as exc:
                failed=True;entry.update(state='failed',error=failure_reason(exc,run/(job+'.log'),env));print('Failed:',job,entry['error'],flush=True)
            status_write(status)
        status['finished_at']=now();status_write(status);print('Private logs and backups:',run);return int(failed)
if __name__=='__main__': sys.exit(main())
