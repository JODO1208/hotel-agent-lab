"""Fictional hotel staff for the team view (Version 6.1). Not real people.

Since 7.4 every person has their own shift (start, end, break) – early, middle, late and a night shift. The night
porter covers housekeeping and maintenance while those departments are off duty: towels at 2 a.m. or a TV that
will not switch on no longer wait until the morning.
"""

# first name, last name, department, role, shift start, shift end, break at, also covers (comma-separated)
STAFF = [
    ("Mara", "Klein", "housekeeping", "lead", "07:00", "15:30", "12:00", ""),
    ("Ali", "Yilmaz", "housekeeping", "staff", "10:30", "19:00", "14:30", ""),
    ("Tom", "Becker", "maintenance", "lead", "07:00", "15:30", "11:30", ""),
    ("Sven", "Ohlsen", "maintenance", "staff", "13:30", "22:30", "17:30", ""),
    ("Lea", "Sommer", "front_desk", "lead", "06:30", "15:00", "11:00", ""),
    ("Nils", "Hoffmann", "front_desk", "staff", "14:30", "23:00", "18:30", ""),
    ("Enzo", "Ricci", "room_service", "lead", "14:00", "22:30", "18:00", ""),
    ("Greta", "Lind", "room_service", "staff", "06:00", "14:30", "10:30", ""),
    # Version 7.4: late shift in housekeeping and a night porter
    ("Paula", "Weber", "housekeeping", "staff", "15:00", "23:30", "19:00", ""),
    ("Kemal", "Arslan", "front_desk", "staff", "22:30", "07:00", "02:30", "housekeeping,maintenance"),
    # Version 12: stand-ins. Ten people cannot run a house around the clock with days off – these five have no usual shift and work when the
    # duty roster (app/hotel/roster.py) needs them.
    ("Samira", "Haddad", "front_desk", "staff", None, None, None, "housekeeping,maintenance"),
    ("Ines", "Duarte", "housekeeping", "staff", None, None, None, "room_service"),
    ("Noor", "Bakker", "housekeeping", "staff", None, None, None, ""),
    ("Olek", "Nowak", "room_service", "staff", None, None, None, "housekeeping"),
    ("Timo", "Falk", "maintenance", "staff", None, None, None, "front_desk"),
]
