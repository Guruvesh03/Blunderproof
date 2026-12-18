# Blunderproof — API Documentation

All **45** routes below were verified directly against `app.main.app.openapi()` under prefix `/api`.
**Global Auth & Rate Limiting**: When `APP_TOKEN` env var is non-empty, every `/api/*` endpoint **except** `GET /api/health` (and `OPTIONS`) requires `Authorization: Bearer <token>` (`401`). Sliding rate limit defaults to `120 req/min` per host (`429`).

---

## 1. Health & Settings
| Method | Path | Request / Query | Response (`200`) | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | — | `{status, database}` | `500` if `SELECT 1` fails |
| `GET` | `/api/settings` | — | `SettingsOut` (`username`, `recent_games_limit`, `time_class`, `my_rating_label`, `drill_time_seconds`, `preferred_style`, `theory_tolerance`, `rating_band`) | — |
| `PUT` | `/api/settings` | `SettingsUpdate` (`recent_games_limit`: `1..200`, `drill_time_seconds`: `0..300`) | `SettingsOut` | `422` validation |

## 2. Sync & Games
| Method | Path | Request / Query | Response | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/sync` | Optional `{limit?: 1..200, time_class?}` | `IngestResponse` (`imported`, `duplicates`, `skipped`, `skipped_reasons`, `game_ids`) | `400` no username, `404` Chess.com user missing, `429` upstream limit, `502` upstream error |
| `POST` | `/api/games/import-pgn` | `{pgn: str(min 1), my_username?}` | `IngestResponse` | `400` empty PGN |
| `GET` | `/api/games` | Query: `time_class`, `color`, `result`, `status`, `limit (1..100, def 25)`, `offset (>=0)` | `GameListResponse` (`total`, `limit`, `offset`, `items`) | `422` |
| `GET` | `/api/games/{game_id}` | Path `game_id` | `GameDetail` (`pgn`, ordered `moves`, `clock_summary`, `game_summary`) | `404` |
| `GET` | `/api/games/{game_id}/export.pgn` | Path `game_id` | Raw `application/x-chess-pgn` attachment with `[%eval]` and `template_text` | `404` |

## 3. Engine & Analysis Queue
| Method | Path | Request | Response | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/games/{game_id}/analyze` | Optional `{quick?: bool}` | `AnalysisJobOut` | `400` in browser mode, `404` |
| `POST` | `/api/games/{game_id}/analysis-upload` | `{depth?: 1..30, positions: [{fen, depth?, lines[]}]}` | `AnalysisUploadOut` | `400` invalid FEN/missing pos, `404` |
| `POST` | `/api/analyze/recent` | Optional `{n?: 1..200 (def 10), quick?}` | `AnalyzeRecentResponse` (`queued_count`, `jobs[]`) | `400` in browser mode |
| `GET` | `/api/jobs` | — | `AnalysisJobOut[]` (latest 50 jobs) | — |
| `POST` | `/api/eval` | `{fen, depth?: 1..30, multipv?: 1..5}` | `EvalResponse` | `400` browser mode / invalid FEN, `503` Stockfish missing/error |

## 4. Analytics & Statistics
| Method | Path | Query | Response |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/stats/clock` | `last (1..200, def 25)` | `ClockStatsOut` (coverage, clock buckets, by phase, time trouble counts, ratio, findings) |
| `GET` | `/api/stats/patterns` | `last (1..200, def settings)` | `PatternsStatsOut` (coverage, `blunder_categories`, `by_phase`, `by_color`, `by_opening`, `accuracy_trend`, `recurring_motifs`, embedded `clock_summary`) |
| `GET` | `/api/stats/focus` | `last (1..200, def settings)` | `FocusOut` (`primary_category`, `headline`, `reason`, `secondary`, up to 3 `evidence[]`, optional cached `coach_paragraph`) |
| `GET` | `/api/stats/openings` | — | `OpeningsReportOut` (`total_games`, `white[]`, `black[]`, `best_opening`, `worst_opening`, `summary_lines`; rows include `matching_course_id`, `matching_family_id`) |

## 5. LLM Explanations & Coach Q&A
| Method | Path | Request | Response | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/moves/{game_id}/{ply}/explain` | Optional `{deep?: bool}` | `ExplainMoveResponse` (`source`, `explanation`, `lesson`, `pattern`, `provider`, `model`, `cached`) | `404` game/ply missing |
| `POST` | `/api/ask` | `{fen, question (1..600)}` | `AskResponse` (`source`, `answer`, `provider`, `model`, `cached`) | `400` invalid FEN, `429` daily ask limit, `503` Stockfish error |
| `GET` | `/api/llm/usage` | — | `LlmUsageOut` (`date`, `configured`, `ask_requests_today`, `ask_daily_limit`, `providers[]`) | — |

## 6. Tactical Drills
| Method | Path | Request / Query | Response | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/drills/generate` | — | `DrillGenerateOut` (`created`, `skipped_duplicates`, `total_drills`) | — |
| `GET` | `/api/drills/next` | Query: `category?`, `exclude?` (CSV IDs) | `DrillNextOut` (`drill`, `due_count`, `new_count`, `total_count`, `categories[]`, `next_due_at`) | — |
| `POST` | `/api/drills/{drill_id}/answer` | `{move_uci, time_ms >=0, time_limit_ms?, evaluations?}` | `DrillAnswerOut` (`verdict`, `win_pct_loss`, `best_line[]`, `new_box`, `interval_days`, `template_text`, `coach_explanation`) | `400` illegal UCI, `404` drill missing, `503`/`500` engine error |

## 7. Openings Catalog, Primers & Courses
| Method | Path | Request / Query | Response | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/openings/preferences` | — | `OpeningPreferencesOut` | — |
| `PUT` | `/api/openings/preferences` | `{preferred_style?, theory_tolerance?}` | `OpeningPreferencesOut` | — |
| `GET` | `/api/openings/catalog` | Query: `tab`, `q`, `theory`, `style`, `level`, `in_games`, `has_course`, `sort`, `limit (1..500)`, `offset` | `CatalogListResponse` (`items[]`, `total`, user prefs) | — |
| `GET` | `/api/openings/suggestion` | — | `SuggestedRepertoireOut` (4 slots: `white`, `vs_e4`, `vs_d4`, `vs_other`) | — |
| `GET` | `/api/openings/catalog/{family_id}` | Path `family_id` | `CatalogDetailOut` (`entry`, `stats`, `games[]`, `courses[]`, `primer`) | `404` |
| `GET` | `/api/openings/catalog/{family_id}/tree` | Path `family_id` | `CatalogTreeOut` (prefix trie nodes with `eco_code`, `eco_name`, `moves`, `line_count`) | `404` |
| `POST` | `/api/openings/catalog/{family_id}/primer` | Query `force (bool)` | `CatalogPrimerOut` | `404` |
| `GET` | `/api/openings/courses` | Query `drafts (bool)` | `OpeningCourseSummaryOut[]` | — |
| `GET` | `/api/openings/courses/{course_id}` | Path `course_id` | `OpeningCourseOut` | `404` |
| `GET` | `/api/openings/progress` | — | `OpeningProgressItemOut[]` | — |
| `POST` | `/api/openings/progress` | `{line_id, correct: bool}` | `OpeningProgressUpdateOut` | — |

## 8. Opening Practice Engine
| Method | Path | Request / Query | Response | Errors |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/practice/difficulties` | — | `PracticeDifficultyOut[]` (5 strength profiles) | — |
| `GET` | `/api/practice/openings/{family_id}/variations` | Path `family_id` | `PracticeVariationOut[]` | `404` |
| `GET` | `/api/practice/recommendations` | Query `limit (1..20)` | `PracticeRecommendationsResponse` | — |
| `GET` | `/api/practice/history` | Query `family_id?`, `limit (1..100)` | `PracticeHistoryOut` (`sessions[]`, `recently_practiced[]`) | — |
| `POST` | `/api/practice/sessions` | `{family_id, variation_mode, variation_id?, user_side, difficulty, mode}` | `201 Created`: `PracticeSessionOut` (pre-pushes White 1st book move if Black) | `400` invalid opts/moves, `404` |
| `GET` | `/api/practice/sessions/{session_id}` | Query `reveal_expected (bool)` | `PracticeSessionOut` | `404` |
| `POST` | `/api/practice/sessions/{session_id}/move` | `{move (SAN/UCI), expected_version?}` | `PracticeSessionOut` (enforces forced replies or records deviation) | `400` illegal move, `404`, `409` stale version / wrong turn / deviated |
| `POST` | `/api/practice/sessions/{session_id}/resolve-deviation` | `{action: retry|continue_free_play|restart, expected_version?}` | `PracticeSessionOut` | `400`, `404`, `409` |
| `POST` | `/api/practice/sessions/{session_id}/engine-move` | `{expected_version?, browser_move_uci?}` | `PracticeSessionOut` (Stockfish move post-opening) | `400`, `404`, `409` in_opening/stale, `503` Stockfish unavailable |
| `POST` | `/api/practice/sessions/{session_id}/undo` | — | `PracticeSessionOut` | `404`, `409` initial move or completed |
| `POST` | `/api/practice/sessions/{session_id}/restart` | Optional `{variation_id?}` | `PracticeSessionOut` | `404` |
| `POST` | `/api/practice/sessions/{session_id}/resign` | — | `PracticeSessionOut` (`completed` + honest report) | `404` |
| `POST` | `/api/practice/sessions/{session_id}/claim-draw` | — | `PracticeSessionOut` (3-fold repetition or 50-move draw) | `404`, `409` not claimable |
| `POST` | `/api/practice/sessions/{session_id}/next-variation` | — | `PracticeSessionOut` (next variation in `"all"` queue) | `404`, `409` queue exhausted |

---

## 9. Endpoint Audit Observations
- **Unused by current Frontend UI**: `GET /api/openings/courses` (catalog replaced legacy course index, though `/openings?course=...` still uses `/courses/{course_id}`), `GET/PUT /api/openings/preferences` (`SettingsPage` uses `/settings`), and `/api/health` (infrastructure probe). Zero broken or duplicate route paths.
- **Inconsistent Engine 5xx Behavior**: Global handler returns `503` on `StockfishError`; `POST /api/drills/{id}/answer` catches `StockfishError` locally and returns `500` instead of `503`.
