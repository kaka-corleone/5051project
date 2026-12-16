"""Extract an allowlist of measurements. Run only with the original local exports."""
from pathlib import Path
import csv, json, hashlib
root = Path(__file__).resolve().parent
base = root.parent/'outputs/demo_assets'
def read(file):
    return json.loads(file.read_text())
new = base/'fr_unique300'
old = base/'ablation4_shared300'
d = read(new/'comparison.json')
a = read(old/'comparison.json')
meta = read(new/'report_extra_metadata.json')
assert read(new/'allocation.json') == read(old/'allocation.json')
routes = {x['question_id']:x['frames'] for x in read(new/'allocation.json')['routes']}
arms = list(d['totals'])
prior={(r['question_id'],r['condition']):r for r in a['rows']}
assert len(prior)==len(d['rows'])==1200
with (root/'scores.csv').open('w') as out:
    writer=csv.writer(out)
    writer.writerow('id video length prior arm budget reference answer confidence error stop images seconds old_answer old_images'.split())
    for r in d['rows']:
        q,c=r['question_id'],r['condition']
        p=prior[q,c]
        ans=r['answer'].get('Answer','-')
        assert (ans==r['reference'])==r['correct']
        assert p['reference']==r['reference']
        if c.endswith('_fr'):
            assert r['route']['frames']==routes[q]
        else:
            assert all(p[k]==r[k] for k in ['answer','termination','images','correct'])
        writer.writerow([q,r['video_id'],r['duration'],int(r['prior_development']),c,routes[q],r['reference'],ans,
        int(bool(r['answer'].get('Confidence'))),int(bool(r['error'])),r['termination'] or 'error',r['images'],r['logical_API_seconds'],p['answer'].get('Answer','-'),p['images']])
with (root/'ledgers.csv').open('w') as out:
    w=csv.writer(out)
    w.writerow(['arm','unique','tokens','quoted_CNY','api_calls'])
    for c,t in d['totals'].items():
        assert t['logical_usage']['overall']['total_tokens']==meta[c]['logical_tokens']
        w.writerow([c,meta[c]['unique_frames_sum'],meta[c]['logical_tokens'],t['logical_estimated_CNY'],t['logical_API_calls']])
(root/'inputs.sha256').write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+str(f.relative_to(base))+'\n' for f in [new/'comparison.json',new/'allocation.json',new/'report_extra_metadata.json',old/'comparison.json',old/'allocation.json']))
