% Frequency after the loss of a plant: swing equation of all remaining plants with one TGOV1 governor per responsive plant.
% Reads plants.csv and events.csv from results/reserve_check/matlab and writes matlab.csv and matlab_waves.csv there.
% Usage: run from the repository root, or set ROOT to it first.
if ~exist('ROOT', 'var'), ROOT = pwd; end
folder = fullfile(ROOT, 'results', 'reserve_check', 'matlab');
P = readtable(fullfile(folder, 'plants.csv'));
E = readtable(fullfile(folder, 'events.csv'), 'TextType', 'string');
T1 = 0.4; T2 = 2.0; f0 = 60; tend = 60; t = (0:0.1:tend)';
nadir = zeros(height(E), 1); final = nadir; W = t;
for n = 1:height(E)
    k = P(P.event == E.event(n) & P.bus ~= E.lost_bus(n), :);
    H = sum(k.inertia .* k.sn);
    g = k(k.governor == 1, :); m = height(g);
    x0 = g.p ./ g.sn; top = max(g.pmax, 1.0001 * g.p) ./ g.sn;
    rhs = @(~, y) slope(y, m, x0, top, g.droop, g.t3, g.sn, T1, T2, H, E.lost_mw(n));
    opt = odeset('RelTol', 1e-8, 'AbsTol', 1e-10, 'MaxStep', 0.05);
    [~, y] = ode15s(rhs, t, [x0; x0; 0], opt);
    [~, z] = ode15s(rhs, 0:0.01:tend, [x0; x0; 0], opt);
    f = f0 * (1 + y(:, end));
    nadir(n) = min(f0 * (1 + z(:, end))); final(n) = f(end); W(:, n + 1) = f; %#ok<SAGROW>
    fprintf('event %d: lowest %.4f Hz, end %.4f Hz\n', E.event(n), nadir(n), final(n));
end
writetable(table(E.event, nadir, final, 'VariableNames', {'event', 'matlab_nadir_hz', 'matlab_end_hz'}), fullfile(folder, 'matlab.csv'));
writetable(array2table(W, 'VariableNames', [{'t'}, compose('e%d', E.event')]), fullfile(folder, 'matlab_waves.csv'));

function dy = slope(y, m, x0, top, R, T3, sn, T1, T2, H, lost)
% The valve stops at its limits without wind-up. The turbine is a lead-lag with time constants T2 and T3.
% ode15s can step a little past a limit before the slope becomes zero, so the turbine sees the valve cut at the limit.
v = min(max(y(1:m), 0), top); lag = y(m+1:2*m); w = y(end);
dv = (x0 - w ./ R - v) / T1;
dv((v >= top & dv > 0) | (v <= 0 & dv < 0)) = 0;
dl = (v - lag) ./ T3;
pm = lag + T2 ./ T3 .* (v - lag);
dy = [dv; dl; (sum((pm - x0) .* sn) - lost) / H];
end
