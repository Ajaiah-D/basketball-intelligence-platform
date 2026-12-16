-- One row per team, season, side and play type, 2024-25 on
-- (SynergyPlayTypes, team level, season totals). side 'offense' is what the
-- team ran; 'defense' is what opponents ran against it and how many points
-- per possession they scored. poss_share is the play type's share of the
-- side's possessions, as a percentage.

select
    cast(season as varchar)               as season,
    cast("TEAM_ID" as bigint)             as team_id,
    cast("TEAM_ABBREVIATION" as varchar)  as team_abbreviation,
    cast("SIDE" as varchar)               as side,
    -- Lower-cased like stg_player_play_types ("PRRollMan" -> "prrollman").
    lower(cast("PLAY_TYPE" as varchar))   as play_type,
    cast("POSS" as double)                as possessions,
    cast("POSS_PCT" as double) * 100      as poss_share,
    cast("PPP" as double)                 as ppp
from {{ source('raw', 'team_play_types') }}
qualify row_number() over (
    partition by season, "TEAM_ID", "SIDE", "PLAY_TYPE" order by "POSS" desc
) = 1
