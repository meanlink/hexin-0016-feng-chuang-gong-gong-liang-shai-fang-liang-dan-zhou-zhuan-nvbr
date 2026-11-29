from domain.fixtures import BAYS, observed_durations


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO drying_bays (bay_code, location, exposure, max_weight_g, has_mesh)
               VALUES (%s,%s,%s,%s,%s) ON CONFLICT (bay_code) DO NOTHING""",
            BAYS,
        )
        cursor.executemany(
            """INSERT INTO drying_observations
               (observation_code, exposure, textile, weight_g, humidity_pct, duration_minutes, observed_on)
               VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (observation_code) DO NOTHING""",
            list(observed_durations()),
        )
