"""Read track and via geometry from KiCad board S-expressions."""
import re
from decimal import Decimal

def read_board(raw, add, skipped):
    stack = [[]]
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', raw):
        token = match[0]
        if token == '(':
            node = []
            stack[-1].append(node)
            stack.append(node)
        elif token == ')':
            if len(stack) == 1:
                raise ValueError('Unbalanced KiCad file')
            stack.pop()
        else:
            stack[-1].append(token[1:-1] if token.startswith('"') else token)
    if len(stack) != 1 or len(stack[0]) != 1 or stack[0][0][0] != 'kicad_pcb':
        raise ValueError('Expected a KiCad PCB')
    entries = stack[0][0][1:]
    nets = {e[1]:e[2] for e in entries if e[0]=='net' and len(e)>2}
    layers = [r[1] for e in entries if e[0]=='layers' for r in e[1:] if r[1].endswith('.Cu')]
    if not {'F.Cu','B.Cu'} <= set(layers):
        raise ValueError('Missing KiCad copper layers')
    def mil(x):
        return Decimal(x)/Decimal('0.0254')
    for i,e in enumerate(entries):
        kind = e[0]
        if kind not in ('segment','via'):
            if kind in ('arc','zone','footprint','module') or kind.startswith('gr_'):
                skipped.add({'arc':'圆弧','zone':'铺铜','footprint':'焊盘','module':'焊盘'}.get(kind,'图形'))
            continue
        fields = {r[0]:r[1:] for r in e[1:] if isinstance(r,list)}
        key = fields.get('net',[''])[0]
        net = nets.get(key, key if not key.isdigit() else '')
        tag = fields.get('uuid',fields.get('tstamp',[str(i)]))[0]
        if kind == 'segment':
            layer = fields['layer'][0]
            if layer not in layers:
                raise ValueError('Unknown copper layer '+layer)
            add(layer,net,tag,*map(mil,fields['start']+fields['end']),mil(fields['width'][0]))
        elif (set(fields['layers']) != {'F.Cu','B.Cu'} or 'blind' in e or 'micro' in e
              or 'padstack' in fields or fields.get('remove_unused_layers') not in (None,['no'])):
            skipped.add('特殊过孔')
        else:
            x,y = map(mil,fields['at'])
            for layer in layers:
                add(layer,net,tag,x,y,x,y,mil(fields['size'][0]),False)
