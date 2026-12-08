"""Daily depot sequence for estimated road trips, preserving missing-GPS breaks."""
import pandas as pd

def trip_people(df,day):
    rows=df.loc[df.visit_date.eq(pd.Timestamp(day))].sort_values(['visit_time_local','visit_id'])
    people=[]
    for key,group in rows.groupby('person_key',sort=False):
        points=[];seen=set();previous=None
        conflicts=set()
        for stamp,batch in group.loc[group.location_time_local.notna()].groupby('location_time_local'):
            if len(batch[['latitude','longitude']].drop_duplicates())>1:conflicts.add(stamp)
        for row in group.itertuples():
            stamp=row.location_time_local
            valid=bool(row.coordinate_status=='Ready to map' and pd.notna(stamp) and stamp.normalize()==pd.Timestamp(day) and stamp not in conflicts)
            gps_key=(str(stamp),row.latitude,row.longitude)
            if valid and gps_key in seen:continue
            if valid:seen.add(gps_key)
            gap=(stamp-previous['_time']).total_seconds()/60 if valid and previous and previous['mappable'] else None
            point={'id':str(row.visit_id),'sequence':len(points)+1,'depot':row.depot,'gps':(stamp if valid else row.visit_time_local).isoformat(),
                   'latitude':float(row.latitude) if valid else None,'longitude':float(row.longitude) if valid else None,
                   'mappable':valid,'status':'GPS time missing, outside day or conflicting' if not valid and row.coordinate_status=='Ready to map' else row.coordinate_status,'check_ins':1,
                   'gap_minutes':gap,'long_gap':bool(gap is not None and gap>60),
                   'previous_id':previous['id'] if previous else None,'connect':bool(valid and previous and previous['mappable']),
                   '_time':stamp}
            points.append(point);previous=point
        for p in points:p.pop('_time')
        first=group.iloc[0]
        people.append({'person_key':str(key),'salesman':first.salesman,'region':str(first.region),'visits':len(group),
                       'points':points,'missing_points':sum(not p['mappable'] for p in points),
                       'start':points[0] if points else None})
    return sorted(people,key=lambda p:p['salesman'])
