"""Map the public API onto legacy snapshots without losing structured local fields."""
import json
import re
from datetime import datetime, timezone
from .memewiki_engine import plain_html


def names(value):
    if isinstance(value,str):
        try:value=json.loads(value)
        except ValueError:value=re.split(r'[,，、;；|]',value)
    return [s.strip() for s in value if isinstance(s,str) and s.strip()] if isinstance(value,list) else []


def fields(item):
    html=str(item.get('content_html') or '')
    chunks=re.split(r'<h[1-6]\b[^>]*>(.*?)</h[1-6]\s*>',html,flags=re.I|re.S)
    groups={'origin':[], 'usage':[], 'other':[]}
    def plain(part):
        return plain_html(re.sub(r'</(?:p|li|h[1-6])>|<br\s*/?>','\n',part,flags=re.I)).strip()
    if plain(chunks[0]):groups['other'].append(plain(chunks[0]))
    for title,section in zip(chunks[1::2],chunks[2::2]):
        label=plain(title);text=plain(section)
        if not text:continue
        key='origin' if re.search('来源|起源|出处',label) else 'usage' if re.search('用法|用例|使用|举例',label) else 'other'
        groups[key].append((label+'\n' if key=='other' else '')+text)
    return {k:str(item.get(k) or '\n'.join(parts)).strip() for k,parts in groups.items()}


def seed_has_body(row,item):
    # Only called for the checksum-pinned Oct 26 snapshot. Use the previous UTC
    # day as a conservative cutoff; fresh or incomplete entries require detail.
    if not row or row['title']!=item.get('title') or row['slug']!=item.get('slug'):return False
    try:updated=datetime.fromisoformat(item['updated_at'].replace('Z','+00:00'))
    except (KeyError,AttributeError,ValueError):return False
    return (updated.tzinfo is not None and updated<datetime(2026,10,25,tzinfo=timezone.utc)
            and all(len((row[k] or '').strip())>=3 for k in ('origin','usage','summary')))


def merged(old,item,first):
    old=dict(old or {});new=fields(item)
    old_summary=old.get('summary') or ''
    summary=plain_html(item.get('summary') or '') or old_summary
    if old_summary.startswith(summary.rstrip('…')) and len(old_summary)>len(summary):summary=old_summary
    try:notes=json.loads(old.get('local_notes') or '{}')
    except ValueError:notes={}
    for k in ('origin','usage','other'):
        prior=old.get(k) or ''
        if not new[k] or prior.startswith(new[k]) and len(prior)>len(new[k]):new[k]=prior
        elif first and prior and prior not in new[k]:notes[k]=prior
    try:metadata=json.loads(old.get('metadata') or '{}')
    except ValueError:metadata={}
    metadata.update({k:item[k] for k in ('keywords','images','source_video','cover_url') if k in item})
    if first and old_summary and old_summary not in summary:notes['summary']=old_summary
    aliases=list(dict.fromkeys(names(old.get('aliases'))+names(item.get('aliases'))))
    if old.get('title') and old['title']!=item['title']:aliases=list(dict.fromkeys([*aliases,old['title']]))
    tags=list(dict.fromkeys(names(old.get('tags'))+names(item.get('tags'))))
    encode=lambda data:json.dumps(data,ensure_ascii=False,separators=(',',':'))
    return (item['title'],item['slug'],encode(tags),new['usage'],new['origin'],new['other'],summary,
            encode(aliases),encode(metadata),encode(notes))
