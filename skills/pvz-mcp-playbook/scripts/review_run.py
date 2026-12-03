"""Read-only reduction of PvZ JSONL events for an agent's failure review."""
import argparse
import json
from pathlib import Path

def summarize(path, mode=None, tail=20):
    counts={}; events=[]; malformed=[]; inferred_mode=None
    important={'wave','failure_review_required','battle_failed','normal_level_complete',
               'requested_mode_complete','boss_status','all_finite_modes_completed',
               'performance_sample','last_stand_setup_ready','pause_requested'}
    with Path(path).open(encoding='utf-8-sig') as stream:
        for number,line in enumerate(stream,1):
            if not line.strip():continue
            try:value=json.loads(line)
            except (ValueError,TypeError):
                malformed.append(number);continue
            if not isinstance(value,dict):malformed.append(number);continue
            event=value.get('event','unknown')
            event_mode=value.get('mode',value.get('state',{}).get('mode'))
            if event_mode is not None:inferred_mode=event_mode
            if mode is not None and (event_mode if event_mode is not None else inferred_mode)!=mode:continue
            counts[event]=counts.get(event,0)+1
            if event in important:
                compact={k:v for k,v in value.items() if k not in ('state','formation')}
                compact['line']=number
                if 'formation' in value:compact['formation']=value['formation']
                events.append(compact)
    return {'source':str(Path(path).resolve()),'mode_filter':mode,'event_counts':counts,
            'malformed_lines':malformed,'last_events':events[-tail:],
            'interpretation':'Events describe this log, not an independent native save verification. Review failures and changed plans before retry.'}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log');parser.add_argument('--mode',type=int)
    parser.add_argument('--tail',type=int,default=20)
    args=parser.parse_args()
    if args.tail<1:parser.error('--tail must be positive')
    print(json.dumps(summarize(args.log,args.mode,args.tail),ensure_ascii=True,indent=2))

if __name__=='__main__':main()
