-- 撤挂：住户等不及，提前把仍在挂位上的衣物取走。
-- 撤挂与验干/取件互斥，以先入账的事件为准；撤挂重试不重复产生记录或叫号。
CREATE TABLE IF NOT EXISTS unhang_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slip_code text NOT NULL UNIQUE REFERENCES drying_slips(slip_code),
    unhung_at timestamptz NOT NULL,
    lower_bound_minutes integer NOT NULL CHECK (lower_bound_minutes >= 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 晾单增加撤挂终态；撤挂同样是挂位上的在占终态，需要留下窗口与实挂时刻。
ALTER TABLE drying_slips DROP CONSTRAINT IF EXISTS drying_slips_state_check;
ALTER TABLE drying_slips ADD CONSTRAINT drying_slips_state_check CHECK (
    state IN ('waiting', 'booked', 'hanging', 'ready', 'released', 'withdrawn', 'unhung')
);

-- 010 迁移中的结束时刻约束为匿名表级约束（自动名 drying_slips_checkN），按定义关键片段定位后替换。
DO $$
DECLARE
    target text;
BEGIN
    SELECT conname INTO target FROM pg_constraint
    WHERE conrelid = 'drying_slips'::regclass AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%released%withdrawn%ended_at IS NOT NULL%'
      AND pg_get_constraintdef(oid) NOT LIKE '%unhung%';
    IF target IS NOT NULL THEN
        EXECUTE format('ALTER TABLE drying_slips DROP CONSTRAINT %I', target);
    END IF;
END $$;
ALTER TABLE drying_slips DROP CONSTRAINT IF EXISTS drying_slips_ended_at_check;
ALTER TABLE drying_slips ADD CONSTRAINT drying_slips_ended_at_check CHECK (
    (state IN ('released', 'withdrawn', 'unhung')) = (ended_at IS NOT NULL)
);

-- 晾干观察区分“已知晾干时长”和“撤挂留下的下限（删失样本）”。
-- KDE 估计只使用完单的已知晾干时长（is_censored = false）。
ALTER TABLE drying_observations
    ADD COLUMN IF NOT EXISTS is_censored boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS source_event text NOT NULL DEFAULT 'handover';

ALTER TABLE drying_observations DROP CONSTRAINT IF EXISTS drying_observations_source_event_check;
ALTER TABLE drying_observations ADD CONSTRAINT drying_observations_source_event_check
    CHECK (source_event IN ('handover', 'unhang'));

ALTER TABLE drying_observations DROP CONSTRAINT IF EXISTS drying_observations_censoring_check;
ALTER TABLE drying_observations ADD CONSTRAINT drying_observations_censoring_check
    CHECK ((source_event = 'unhang') = is_censored);

-- 撤挂下限可能短于 5 分钟（实挂后从未湿检即撤挂时为 0），放宽下限约束。
-- 040 迁移的列级 CHECK 自动命名为 drying_observations_duration_minutes_check。
ALTER TABLE drying_observations
    DROP CONSTRAINT IF EXISTS drying_observations_duration_minutes_check;
ALTER TABLE drying_observations ADD CONSTRAINT drying_observations_duration_minutes_check
    CHECK (duration_minutes BETWEEN 0 AND 1440);

-- 同一晾单只能贡献一条观察（完单晾干或撤挂下限二选一）。
CREATE UNIQUE INDEX IF NOT EXISTS one_observation_per_slip
    ON drying_observations (source_slip) WHERE source_slip IS NOT NULL;

CREATE INDEX IF NOT EXISTS observations_known_drying
    ON drying_observations (exposure, textile, observed_on DESC, observation_code)
    WHERE is_censored = false;
