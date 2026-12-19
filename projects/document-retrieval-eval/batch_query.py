"""Process plain text questions, sharing calibration and isolating role and date."""
import argparse
import json
import re
from datetime import date
from pathlib import Path
import retrieval as r

# Intent checks only narrow existing answers. They never grant a permission.
UNSUPPORTED = {
    'invoice': (
        r'\b(proof|prove|proving|confirm|certify|evidence|accepted|valid|verify|verification|establish)\b.*'
        r'\b(residen\w*|address|citizenship|nationality|identity|income|domicile|employment|visa|immigration)\b'
        r'|\b(address|residency|residence|identity|income)\s+(certificate|proof|verification)\b'
        r'|居住|住址|证明.{0,8}住在|证件|身份证明|移民|国籍|收入证明|申请签证|在职证明|落户',
        '票据的证明效力需要接收机构的规则'),
    'pickup': (
        r'\b(friend|someone|somebody|third[- ]party|on behalf|another person|others?|relative|spouse|surname\w*|'
        r'parents?|mother|father|dad|mom|mum|daughter|son|sister|brother|husband|wife|partner|'
        r'stranger|delegate|proxy|colleague|roommate|neighbor|neighbour|share|forward|authorized person|family)\b'
        r'|代取|代领|代拿|帮.{0,4}(拿|取|领)|朋友|他人|别人|同事|陌生人|室友|家人|父母|妈妈|爸爸|母亲|父亲|孩子|女儿|儿子|转发|异姓|不同姓|转交|共用|交给|分享',
        '取件步骤不能证明他人有代取权限')
}


HOLDING_TIME = re.compile(
    r'\b(how long|how many days|deadline|expiry|expire[sd]?)\b|多久|多少天|几天|截止|超期|过期',
    re.I,
)


def validate(text, as_of, role):
    if role not in ('public','staff'):
        raise ValueError('unknown role')
    if not isinstance(as_of, str) or date.fromisoformat(as_of).isoformat()!=as_of:
        raise ValueError('use YYYY-MM-DD')
    if not isinstance(text,str) or not text.strip() or len(text)>2000:
        raise ValueError('one non-empty question, at most 2000 characters')


class Batch:
    def __init__(self):
        self.gate, _ = r.choose_gate(r.case_rankings(r.CALIBRATION,'multilingual'))
        self.visible = {}

    def inspect(self, text, as_of=r.DEFAULT_DATE, role='public', *, check_scope=False):
        validate(text,as_of,role)
        pair=(as_of,role)
        if pair not in self.visible:
            if len(self.visible)>=256:
                self.visible.clear()
            self.visible[pair]=tuple(r.visible_passages(as_of,role))
        matches = r.ranking(self.visible[pair],text,'multilingual')
        hit = r.decision(matches,self.gate,r.topics(text),set(r.lexical(text)))
        answer={'date':as_of,'role':role,'status':'cited' if hit else 'review',
                'evidence':{'citation':hit.citation,'text':hit.text} if hit else None}
        if check_scope and hit and hit.document in UNSUPPORTED:
            condition,reason = UNSUPPORTED[hit.document]
            if re.search(condition, text, re.I):
                answer.update(status='review', evidence=None, reason=reason)
            elif (hit.document == 'pickup' and hit.citation.endswith('/code')
                  and HOLDING_TIME.search(text)):
                answer.update(status='review', evidence=None,
                              reason='取件码说明没有列出包裹保管期限')
        return answer

    def many(self, lines, as_of=r.DEFAULT_DATE, role='public', *, check_scope=False):
        rows=[]
        for n,line in enumerate(lines,1):
            if not isinstance(line, str):
                raise ValueError(f'line {n}: expected text')
            if not line.strip():
                continue
            if len(rows)>=5000:
                raise ValueError('at most 5000 non-empty lines per batch')
            try:
                rows.append(dict(line=n, **self.inspect(line.strip(),as_of,role,check_scope=check_scope)))
            except ValueError as e:
                raise ValueError(f'line {n}: {e}') from e
        if not rows:
            raise ValueError('no questions')
        return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('file', type=Path)
    cli.add_argument('--role',choices=('public','staff'),default='public')
    cli.add_argument('--date',default=r.DEFAULT_DATE)
    cli.add_argument('--check-scope',action='store_true')
    args=cli.parse_args()
    try:
        if args.file.stat().st_size>8000000:
            raise ValueError('input over 8 MB')
        with args.file.open(encoding='utf-8-sig') as lines:
            rows=Batch().many(lines,args.date,args.role,check_scope=args.check_scope)
    except (ValueError,OSError) as e:
        cli.exit(2,f'batch_query: {e}\n')
    print(json.dumps(rows,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
