#!/usr/bin/env python3
"""Generate TMB L9/L10 scheduled stop times for a date range from GTFS text files."""
import argparse,csv,datetime as dt,json,collections
from pathlib import Path
LINES={'L9N','L9S','L10N','L10S'}
def read(folder,name):
 with (folder/name).open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
def generate(folder,start,days):
 routes={r['route_id']:r['route_short_name'] for r in read(folder,'routes.txt') if r['route_short_name'] in LINES}
 stops={r['stop_id']:r for r in read(folder,'stops.txt') if r['stop_id'].startswith('1.')}
 trips={r['trip_id']:(routes[r['route_id']],r['service_id'],r['trip_headsign']) for r in read(folder,'trips.txt') if r['route_id'] in routes}
 weekly=list(read(folder,'calendar.txt'))
 exceptions=collections.defaultdict(list)
 for r in read(folder,'calendar_dates.txt'):exceptions[r['date']].append(r)
 dates=[start+dt.timedelta(days=i) for i in range(days)]
 valid={}
 for date in dates:
  key=date.strftime('%Y%m%d'); active={r['service_id'] for r in weekly if r['start_date']<=key<=r['end_date'] and r[date.strftime('%A').lower()]=='1'}
  for r in exceptions[key]:
   if r['exception_type']=='1':active.add(r['service_id'])
   elif r['exception_type']=='2':active.discard(r['service_id'])
  valid[key]=active
 schedule={d.strftime('%Y-%m-%d'):{} for d in dates}
 for r in read(folder,'stop_times.txt'):
  trip=trips.get(r['trip_id'])
  if not trip or r['stop_id'] not in stops:continue
  line,service,destination=trip
  if destination.strip().casefold()==stops[r['stop_id']]['stop_name'].strip().casefold():continue
  for date in dates:
   key=date.strftime('%Y%m%d')
   if service not in valid[key]:continue
   day=schedule[date.isoformat()]
   stopcode=stops[r['stop_id']]['stop_code']
   if not stopcode:continue
   line_map=day.setdefault(stopcode,{})
   times=line_map.setdefault(line,[])
   times.append([r['departure_time'],destination])
 for day in schedule.values():
  for line_map in day.values():
   for line,times in line_map.items():times.sort(key=lambda x:x[0])
 return {'source':'TMB GTFS','timezone':'Europe/Madrid','generated_for':list(schedule),'schedule':schedule}
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--gtfs',type=Path,default=Path('.'));ap.add_argument('--start',default=dt.date.today().isoformat());ap.add_argument('--days',type=int,default=7);ap.add_argument('--out',type=Path,default=Path('metro_schedule.json'));a=ap.parse_args()
 if not 1<=a.days<=31:ap.error('--days must be 1..31')
 data=generate(a.gtfs,dt.date.fromisoformat(a.start),a.days)
 a.out.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
 print('Saved',a.out,'bytes',a.out.stat().st_size)
