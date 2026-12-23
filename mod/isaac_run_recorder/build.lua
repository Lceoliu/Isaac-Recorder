-- 游戏构建检测与 Repentance+ 在线局惰性（phase17-repplus-static；docs/REPPLUS_PORT.md §3/§5）。
--
-- 构建：
--   * Lua 侧：Repentance+ 的 resources/scripts/main.lua 定义全局 REPENTANCE_PLUS = true（J460 main.lua 第 169 行，静态证据）；
--     J746（离线 GOG 忏悔）的 main.lua 只有 37 行，不定义它。所以 REPENTANCE_PLUS == true -> "repplus"，否则 "repentance"。
--   * DLL 侧：rr_mt.dll（phase17 起）导出 RRMT_Build() -> (构建 id "j746"/"j460"/"unknown", 在线 -1/0/1, 功能位掩码)。
--     旧 DLL 没有这个导出：dll = nil。
-- 在线局：Repentance+ 有联机。联机局里全局 MT 由主机开局时的状态包同步（J460 0x5172F0 写 / 0x517FD0 读，见 REPPLUS_PORT §2），
--   录制器对 MT 的任何写入都会造成 desync，所以在线局里录制器必须完全惰性：不 reseed、不开 run 文件、不改任何输入。
--   J460 上 Lua 没有可用的"是否在线"接口（LuaDocs 与 EXE 字符串里都没有），只能靠 DLL 读 Manager 的在线标志（静态推断，未实机验证）。
--   Repentance+ 上拿不到 DLL 的在线判断（没有 DLL / 旧 DLL / profile 没有 online 条目）时同样惰性（宁可不录），除非环境变量
--   IRR_ALLOW_UNKNOWN_ONLINE=1。J746 上这个模块只提供 header 信息，不改变任何行为。
local M = {lua = "repentance", dll = nil, online_probe = nil, features = nil, luadebug = false, repplus = false,
	allow_unknown_online = false, fn = nil, reason = "not_initialised"}

function M.init(MT, getenv)
	if rawget(_G, "REPENTANCE_PLUS") == true then M.lua = "repplus" end
	M.luadebug = rawget(_G, "_LUADEBUG") == true
	M.allow_unknown_online = getenv("IRR_ALLOW_UNKNOWN_ONLINE") == "1"
	M.reason = "ok"
	if MT and MT.dll and package and package.loadlib then
		local ok, f = pcall(package.loadlib, MT.dll, "RRMT_Build")
		if ok and f then
			M.fn = f
			local ok2, id, on, feat = pcall(f)
			if ok2 then M.dll, M.online_probe, M.features = id, on, feat end
		else
			M.reason = "dll has no RRMT_Build (old build)"
		end
	end
	M.repplus = M.lua == "repplus" or M.dll == "j460"
	-- phase19：rr_mt.dll 的 Steam 统计代理 / seed 局直接开局的计数（RRMT_SteamStats；旧 DLL 没有 = nil）
	if MT and MT.dll and package and package.loadlib then
		local ok, f = pcall(package.loadlib, MT.dll, "RRMT_SteamStats")
		if ok and f then M.stats_fn = f end
		local okp, fp = pcall(package.loadlib, MT.dll, "RRMT_SteamStatsProbe")
		if okp and fp then M.probe_fn = fp end
	end
	M.probe_wanted = getenv("IRR_STEAM_PROBE") == "1"
	return M
end

-- phase19：Steam 统计代理与 seed 局开局的状态（header.build.safety / end.safety）；没有导出时 nil
function M.safety()
	if not M.stats_fn or not M.repplus then return nil end  -- J746：不写这个字段（行为与以前相同）
	local ok, on, ctx, sup, last, slots, arm, sng, conv = pcall(M.stats_fn)
	if not ok then return nil end
	local t = {nosteamstats = on, ctx_calls = ctx, suppressed = sup, last = last, slots = slots, start_seed = arm,
		start_new_game_calls = sng, start_converted = conv}
	-- IRR_STEAM_PROBE=1：第一次取状态时做一次不可能解锁的自检（不存在的成就名，见 rr_mt.cpp RRMT_SteamStatsProbe）
	if M.probe_wanted and M.probe_fn and not M.probe then
		local okp, pok, res, before, after, via = pcall(M.probe_fn)
		M.probe = okp and {ok = pok, result = res, suppressed_before = before, suppressed_after = after, via_proxy = via}
			or {ok = 0, err = tostring(pok)}
	end
	t.probe = M.probe
	return t
end

-- 现在的在线状态：1 在线、0 不在线、-1 DLL 不检测、nil 没有 DLL 的判断
function M.online_now()
	if not M.fn then return nil end
	local ok, _, on = pcall(M.fn)
	if ok then return on end
	return nil
end

-- A single Jacob & Esau selection creates two player entities. Do not
-- mistake the same two characters on separate controllers for solo play.
function M.solo()
    local n = Game():GetNumPlayers()
    if n < 2 then return true end
    if n ~= 2 then return false end
    local a, b = Isaac.GetPlayer(0), Isaac.GetPlayer(1)
    if a.ControllerIndex ~= b.ControllerIndex then return false end
    local x, y = a:GetPlayerType(), b:GetPlayerType()
    return (x == PlayerType.PLAYER_JACOB and y == PlayerType.PLAYER_ESAU)
        or (x == PlayerType.PLAYER_THEFORGOTTEN_B and y == PlayerType.PLAYER_THESOUL_B)
end

-- 是否必须保持惰性；第二个返回值是原因。J746（非 Repentance+）恒为 false。
function M.inert()
    if M.passive then return not M.solo(), "single-player recording only" end
	if not M.repplus then return false, nil end
	local on = M.online_now()
	if on == 1 then return true, "online session" end
	if on == 0 then return false, nil end
	if M.allow_unknown_online then return false, nil end
	return true, "online state unknown on Repentance+ (no rr_mt.dll online probe); set IRR_ALLOW_UNKNOWN_ONLINE=1 to record anyway"
end

-- header.build
function M.header()
	return {lua = M.lua, dll = M.dll, online_probe = M.online_now(), features = M.features, luadebug = M.luadebug,
		mode = M.checkpoints and "checkpoint-j514-v1" or (M.passive and "passive-j514" or nil), repplus = M.repplus, reason = M.reason, safety = M.safety()}
end

return M
