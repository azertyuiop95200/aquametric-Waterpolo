"""One-to-one point evaluation; partial references do not establish precision.
Track endpoint continuity is not whole-track identity accuracy.
"""
from math import hypot, isfinite


def _finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _point(p):
    if not isinstance(p, (list, tuple)) or len(p) != 2 or not all(_finite_number(v) for v in p):
        raise ValueError('Point fini en pixels requis.')
    return p


def evaluate_points(reference, predictions, tolerance_px, *, completeness='partial'):
    if not isinstance(completeness, str) or completeness not in {'partial','complete','unknown'}:
        raise ValueError('Couverture invalide.')
    if not _finite_number(tolerance_px) or tolerance_px <= 0:
        raise ValueError('Tolérance positive requise.')
    if not isinstance(reference,dict) or not isinstance(predictions,list) or len(reference)>100 or len(predictions)>500:
        raise ValueError('Registre invalide.')
    for key,p in reference.items():
        if not isinstance(key,str) or not key:raise ValueError('Identifiant invalide.')
        _point(p)
    for p in predictions:_point(p)
    if completeness=='unknown':
        if reference:raise ValueError('Référence inconnue non vide.')
        return dict(evaluated=False,completeness=completeness,marked=0,predictions=len(predictions),matches={},matched=None,missed=None,unmatched_predictions=None,precision=None,recall=None)
    # Successive shortest augmenting paths: maximize cardinality first,
    # then minimize total Euclidean error over all feasible assignments.
    from collections import deque
    keys = sorted(reference)
    nr, np = len(keys), len(predictions)
    sink = nr + np + 1
    graph = [[] for _ in range(sink + 1)]
    def edge(a, b, cost):
        graph[a].append([b, len(graph[b]), 1, cost])
        graph[b].append([a, len(graph[a])-1, 0, -cost])
    for i, key in enumerate(keys, 1):
        edge(0, i, 0)
        x, y = reference[key]
        for j, p in enumerate(predictions):
            d = hypot(x-p[0], y-p[1])
            if d <= tolerance_px:
                edge(i, nr+1+j, d)
    for j in range(np):
        edge(nr+1+j, sink, 0)
    while True:
        dist = [float('inf')] * len(graph)
        prev = [None] * len(graph)
        dist[0] = 0
        queue = deque([0])
        queued = {0}
        while queue:
            a = queue.popleft()
            queued.remove(a)
            for k, (b, rev, cap, cost) in enumerate(graph[a]):
                candidate = dist[a] + cost
                if cap and candidate < dist[b] - 1e-10:
                    dist[b], prev[b] = candidate, (a, k)
                    if b not in queued:
                        queue.append(b)
                        queued.add(b)
        if prev[sink] is None:
            break
        b = sink
        while b:
            a, k = prev[b]
            e = graph[a][k]
            e[2] = 0
            graph[b][e[1]][2] = 1
            b = a
    assigned = {b-nr-1: key for i, key in enumerate(keys, 1)
                for b, _, cap, _ in graph[i]
                if nr+1 <= b < sink and cap == 0}
    matches={i:dict(prediction_index=j,error_px=round(hypot(reference[i][0]-predictions[j][0],reference[i][1]-predictions[j][1]),4)) for j,i in assigned.items()}
    n=len(matches)
    return dict(evaluated=True,completeness=completeness,marked=len(reference),predictions=len(predictions),matches=matches,matched=n,missed=len(reference)-n,unmatched_predictions=len(predictions)-n,precision=n/len(predictions) if completeness=='complete' and predictions else None,recall=n/len(reference) if reference else None)


def endpoint_continuity(start_ref,end_ref,start_predictions,end_predictions,tolerance_px):
    """Predictions have point and track_id. IDs must be unique within each frame."""
    def evaluate(ref,preds):
        if not isinstance(preds, list) or any(not isinstance(p, dict) or not {'track_id', 'point'} <= p.keys() for p in preds):
            raise ValueError('Enregistrement de piste invalide.')
        ids=[p['track_id'] for p in preds]
        if any(type(i) is not int or i<1 for i in ids) or len(set(ids))!=len(ids):raise ValueError('Identifiants de piste invalides.')
        result=evaluate_points(ref,[p['point'] for p in preds],tolerance_px)
        return {key:ids[m['prediction_index']] for key,m in result['matches'].items()}
    a=evaluate(start_ref,start_predictions);b=evaluate(end_ref,end_predictions)
    shared=sorted(set(start_ref)&set(end_ref));rows=[]
    reverse={i:k for k,i in a.items()}
    for k in shared:
        x,y=a.get(k),b.get(k)
        if x is None or y is None:status='missing_endpoint'
        elif x==y:status='same_track_id'
        elif y in reverse and reverse[y]!=k:status='contradictory_endpoint_link'
        else:status='different_track_id'
        rows.append(dict(reference_id=k,start_track_id=x,end_track_id=y,status=status))
    counts={s:sum(r['status']==s for r in rows) for s in ('missing_endpoint','same_track_id','different_track_id','contradictory_endpoint_link')}
    both=len(rows)-counts['missing_endpoint']
    return dict(shared_reference_ids=len(rows),both_endpoints_matched=both,**counts,endpoint_retention=counts['same_track_id']/both if both else None,rows=rows,note='Concordance des identifiants aux deux bornes uniquement, pas une validation des identités intermédiaires.')
