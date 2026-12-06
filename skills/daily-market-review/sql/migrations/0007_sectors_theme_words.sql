-- #32：事件 sectors 改记当日市场主叙事主题词。
-- 只允许写入收盘涨停；炸板、跌停不得新写。
-- replace_direction 仅当目标仍是收盘涨停时迁移 sectors。
-- 同步路径仍可原样搬运历史行，不清空旧数据。

CREATE OR REPLACE FUNCTION marketreview.apply_detail_patch(
  p_trade_date text,
  p_patch jsonb,
  p_batch text
) RETURNS void
LANGUAGE plpgsql
SET search_path = marketreview, pg_temp
AS $fn$
#variable_conflict use_variable
DECLARE
  market text;
  code text;
  direction text;
  key text;
  parent_closed boolean;
  allowed text[] := ARRAY[
    'market', 'code', 'direction', 'previous_turnover_amount', 'auction_amount',
    'previous_close', 'open_price', 'turnover_amount', 'turnover_rate',
    'seal_amount', 'first_limit_time', 'close_price', 'stock_float_market_cap',
    'is_leader', 'note', 'sectors', 'limit_up_reasons'
  ];
  scalar_fields text[] := ARRAY[
    'previous_turnover_amount', 'auction_amount', 'previous_close', 'open_price',
    'turnover_amount', 'turnover_rate', 'seal_amount', 'first_limit_time',
    'close_price', 'stock_float_market_cap', 'is_leader', 'note'
  ];
  number_fields text[] := ARRAY[
    'previous_turnover_amount', 'auction_amount', 'previous_close', 'open_price',
    'turnover_amount', 'turnover_rate', 'seal_amount',
    'close_price', 'stock_float_market_cap'
  ];
  sectors text[];
  reasons text[];
BEGIN
  IF p_patch IS NULL OR jsonb_typeof(p_patch) <> 'object' THEN
    PERFORM marketreview.raise_app('INVALID_REQUEST', '[INVALID_REQUEST] 明细必须为对象');
  END IF;
  FOR key IN SELECT jsonb_object_keys(p_patch)
  LOOP
    IF key <> ALL(allowed) THEN
      IF key IN ('auction_ratio', 'open_change', 'seal_ratio') THEN
        PERFORM marketreview.raise_app('UNKNOWN_FIELD', format('[UNKNOWN_FIELD] %s 是读取派生字段，不能写入', key));
      END IF;
      PERFORM marketreview.raise_app('UNKNOWN_FIELD', format('[UNKNOWN_FIELD] 未知字段：%s', key));
    END IF;
  END LOOP;
  market := marketreview.require_market(marketreview.json_text(p_patch -> 'market', 'market', false));
  code := marketreview.require_code(marketreview.json_text(p_patch -> 'code', 'code', false));
  direction := marketreview.require_direction(marketreview.json_text(p_patch -> 'direction', 'direction', false));
  IF jsonb_exists(p_patch, 'sectors') AND direction <> 'up' THEN
    PERFORM marketreview.raise_app(
      'INVALID_REQUEST',
      '[INVALID_REQUEST] sectors 只允许写入收盘涨停；炸板、跌停不写主题词'
    );
  END IF;
  IF jsonb_exists(p_patch, 'limit_up_reasons') AND direction <> 'up' THEN
    PERFORM marketreview.raise_app('INVALID_REQUEST', '[INVALID_REQUEST] limit_up_reasons 只允许写入 direction=up 的事件');
  END IF;
  IF jsonb_exists(p_patch, 'first_limit_time') AND direction <> 'up' THEN
    PERFORM marketreview.raise_app('INVALID_REQUEST', '[INVALID_REQUEST] first_limit_time 只允许写入 direction=up 的事件');
  END IF;
  SELECT event_row.closed_at_limit = 1
  INTO parent_closed
  FROM marketreview.daily_price_limit_event AS event_row
  WHERE event_row.trade_date = p_trade_date
    AND event_row.market = market
    AND event_row.code = code
    AND event_row.direction = direction;
  IF NOT FOUND THEN
    PERFORM marketreview.raise_app('PARENT_EVENT_MISSING', '[PARENT_EVENT_MISSING] 父事件不存在');
  END IF;
  IF jsonb_exists(p_patch, 'sectors') AND NOT parent_closed THEN
    PERFORM marketreview.raise_app(
      'INVALID_REQUEST',
      '[INVALID_REQUEST] sectors 只允许写入收盘涨停；炸板、跌停不写主题词'
    );
  END IF;
  IF jsonb_exists_any(p_patch, scalar_fields) THEN
    INSERT INTO marketreview.daily_price_limit_event_detail (
      trade_date, market, code, direction, created_at, updated_at
    ) VALUES (p_trade_date, market, code, direction, p_batch, p_batch)
    ON CONFLICT ON CONSTRAINT daily_price_limit_event_detail_pkey DO NOTHING;
    FOREACH key IN ARRAY scalar_fields
    LOOP
      IF NOT jsonb_exists(p_patch, key) THEN
        CONTINUE;
      END IF;
      IF key = ANY(number_fields) THEN
        EXECUTE format(
          'UPDATE marketreview.daily_price_limit_event_detail
           SET %I = $1, updated_at = $2
           WHERE trade_date = $3 AND market = $4 AND code = $5 AND direction = $6',
          key
        ) USING marketreview.json_detail_number(p_patch -> key, key), p_batch,
          p_trade_date, market, code, direction;
      ELSIF key = 'first_limit_time' THEN
        UPDATE marketreview.daily_price_limit_event_detail AS detail_row
        SET first_limit_time = marketreview.json_limit_time(p_patch -> 'first_limit_time', 'first_limit_time'),
            updated_at = p_batch
        WHERE detail_row.trade_date = p_trade_date
          AND detail_row.market = market
          AND detail_row.code = code
          AND detail_row.direction = direction;
      ELSIF key = 'is_leader' THEN
        UPDATE marketreview.daily_price_limit_event_detail AS detail_row
        SET is_leader = marketreview.bool_to_smallint(
              marketreview.json_bool(p_patch -> 'is_leader', 'is_leader', true)
            ),
            updated_at = p_batch
        WHERE detail_row.trade_date = p_trade_date
          AND detail_row.market = market
          AND detail_row.code = code
          AND detail_row.direction = direction;
      ELSE
        UPDATE marketreview.daily_price_limit_event_detail AS detail_row
        SET note = NULLIF(btrim(marketreview.json_text(p_patch -> 'note', 'note', true)), ''),
            updated_at = p_batch
        WHERE detail_row.trade_date = p_trade_date
          AND detail_row.market = market
          AND detail_row.code = code
          AND detail_row.direction = direction;
      END IF;
    END LOOP;
  END IF;
  IF jsonb_exists(p_patch, 'sectors') THEN
    sectors := marketreview.json_string_list(p_patch -> 'sectors', 'sectors');
    PERFORM marketreview.replace_text_list(
      'daily_price_limit_event_sector', p_trade_date, market, code, direction, sectors
    );
  END IF;
  IF jsonb_exists(p_patch, 'limit_up_reasons') THEN
    reasons := marketreview.json_string_list(p_patch -> 'limit_up_reasons', 'limit_up_reasons');
    PERFORM marketreview.replace_text_list(
      'daily_price_limit_event_reason', p_trade_date, market, code, direction, reasons
    );
  END IF;
END;
$fn$;

CREATE OR REPLACE FUNCTION marketreview.replace_direction(p_request jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SET search_path = marketreview, pg_temp
AS $fn$
#variable_conflict use_variable
DECLARE
  day text;
  batch text;
  market text;
  code text;
  old_direction text;
  event_body jsonb;
  new_direction text;
  new_closed_at_limit integer;
  detail_row marketreview.daily_price_limit_event_detail%ROWTYPE;
  detail_exists boolean;
  sectors text[];
  reasons text[];
  new_revision bigint;
BEGIN
  PERFORM marketreview.assert_schema(p_request);
  day := marketreview.require_request_trade_date(p_request);
  batch := marketreview.require_batch_time(p_request);
  market := marketreview.require_market(marketreview.json_text(p_request -> 'market', 'market', false));
  code := marketreview.require_code(marketreview.json_text(p_request -> 'code', 'code', false));
  old_direction := marketreview.require_direction(
    marketreview.json_text(p_request -> 'old_direction', 'old_direction', false)
  );
  event_body := marketreview.parse_event_body(p_request -> 'event');
  IF (event_body ->> 'market') <> market OR (event_body ->> 'code') <> code THEN
    PERFORM marketreview.raise_app('INVALID_REQUEST', '[INVALID_REQUEST] 替换事件的 market/code 必须与目标一致');
  END IF;
  new_direction := event_body ->> 'direction';
  IF new_direction = old_direction THEN
    PERFORM marketreview.raise_app('INVALID_REQUEST', '[INVALID_REQUEST] 方向未变化');
  END IF;
  new_closed_at_limit := (event_body ->> 'closed_at_limit')::integer;
  PERFORM marketreview.lock_ledger();
  IF NOT EXISTS (
    SELECT 1 FROM marketreview.daily_price_limit_event AS event_row
    WHERE event_row.trade_date = day
      AND event_row.market = market
      AND event_row.code = code
      AND event_row.direction = old_direction
  ) THEN
    PERFORM marketreview.raise_app('REPLACE_SOURCE_MISSING', '[REPLACE_SOURCE_MISSING] 被替换事件不存在');
  END IF;
  IF EXISTS (
    SELECT 1 FROM marketreview.daily_price_limit_event AS event_row
    WHERE event_row.trade_date = day
      AND event_row.market = market
      AND event_row.code = code
      AND event_row.direction = new_direction
  ) THEN
    PERFORM marketreview.raise_app('REPLACE_TARGET_EXISTS', '[REPLACE_TARGET_EXISTS] 目标方向已存在');
  END IF;
  SELECT * INTO detail_row
  FROM marketreview.daily_price_limit_event_detail AS detail_src
  WHERE detail_src.trade_date = day
    AND detail_src.market = market
    AND detail_src.code = code
    AND detail_src.direction = old_direction;
  detail_exists := FOUND;
  SELECT COALESCE(array_agg(sector_row.value ORDER BY sector_row.position), ARRAY[]::text[])
  INTO sectors
  FROM marketreview.daily_price_limit_event_sector AS sector_row
  WHERE sector_row.trade_date = day
    AND sector_row.market = market
    AND sector_row.code = code
    AND sector_row.direction = old_direction;
  SELECT COALESCE(array_agg(reason_row.value ORDER BY reason_row.position), ARRAY[]::text[])
  INTO reasons
  FROM marketreview.daily_price_limit_event_reason AS reason_row
  WHERE reason_row.trade_date = day
    AND reason_row.market = market
    AND reason_row.code = code
    AND reason_row.direction = old_direction;
  DELETE FROM marketreview.daily_price_limit_event AS event_row
  WHERE event_row.trade_date = day
    AND event_row.market = market
    AND event_row.code = code
    AND event_row.direction = old_direction;
  INSERT INTO marketreview.daily_price_limit_event (
    trade_date, market, code, name, direction, closed_at_limit, limit_rate_bp, streak_height,
    created_at, updated_at
  ) VALUES (
    day, market, code, event_body ->> 'name', new_direction,
    new_closed_at_limit,
    (event_body ->> 'limit_rate_bp')::integer,
    (event_body ->> 'streak_height')::integer,
    batch, batch
  );
  IF detail_exists THEN
    INSERT INTO marketreview.daily_price_limit_event_detail (
      trade_date, market, code, direction,
      previous_turnover_amount, auction_amount, previous_close, open_price,
      turnover_amount, turnover_rate, seal_amount, first_limit_time,
      close_price, stock_float_market_cap, is_leader, note, created_at, updated_at
    ) VALUES (
      day, market, code, new_direction,
      detail_row.previous_turnover_amount, detail_row.auction_amount, detail_row.previous_close,
      detail_row.open_price, detail_row.turnover_amount, detail_row.turnover_rate,
      detail_row.seal_amount,
      CASE WHEN new_direction = 'up' THEN detail_row.first_limit_time ELSE NULL END,
      detail_row.close_price, detail_row.stock_float_market_cap,
      detail_row.is_leader, detail_row.note, batch, batch
    );
  END IF;
  IF new_direction = 'up' AND new_closed_at_limit = 1 THEN
    PERFORM marketreview.replace_text_list(
      'daily_price_limit_event_sector', day, market, code, new_direction, sectors
    );
  END IF;
  IF new_direction = 'up' THEN
    PERFORM marketreview.replace_text_list(
      'daily_price_limit_event_reason', day, market, code, new_direction, reasons
    );
  END IF;
  new_revision := marketreview.bump_revision();
  PERFORM marketreview.insert_history(
    'event',
    jsonb_build_object('trade_date', day, 'market', market, 'code', code),
    new_revision,
    'direction_replace',
    true,
    true,
    NULL
  );
  RETURN marketreview.write_result(new_revision, false);
END;
$fn$;
