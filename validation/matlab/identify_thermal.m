
clear; clc; close all;
here = fileparts(mfilename("fullpath"));
dataDir = fullfile(here, "..", "data");
S = read_fred_sections(fullfile(dataDir, "exp1_heater_openloop_25_40_0.csv"));
T = S.temperature;
t_raw = T{:, 1};            
T_raw = T{:, 4};           
u_raw = T{:, 6} / 100;      

%% 1. 
dt = 0.2;                                   % s
t  = (t_raw(1):dt:t_raw(end))';
Tm = interp1(t_raw, T_raw, t, "linear");    % measured temperature on the grid
u  = interp1(t_raw, u_raw, t, "previous");  % duty is piecewise constant
w  = 25;                                    % 5 s moving average before differentiating
Ts = movmean(Tm, w);
dTdt = gradient(Ts, dt);
T_amb = median(T_raw(1:20));                % ambient = first seconds, heater off
K = 273.15;

%% 2. Least squares for each delay candidate, scored by open-loop replay
taus = 0:2:60;
P = nan(numel(taus), 3);                    % [K2, Ktheta, K1] per tau
rmse = nan(size(taus));
for k = 1:numel(taus)
    n = round(taus(k) / dt);
    Td = [repmat(Ts(1), n, 1); Ts(1:end - n)];           % T(t - tau), held at the initial value
    keep = (1:numel(t))' > n + w;                        % drop the edges of the shift and the filter
    A = [u, -(Td - T_amb), -((Td + K).^4 - (T_amb + K)^4)];
    p = A(keep, :) \ dTdt(keep);                         % ordinary least squares
    P(k, :) = p';
    Tsim = replay(t, u, p, taus(k), T_amb, Tm(1));
    rmse(k) = sqrt(mean((Tsim - Tm).^2));
end
[rmse_min, i_min] = min(rmse);

% The RMSE keeps falling slowly up to the end of the grid, so the minimum alone does not fix tau. Two bounds:
% the temperature keeps rising ~10 s after the duty is cut to 0 % (tau cannot be shorter than that), and for
% tau above ~50 s the fitted Ktheta turns negative (no convection: unphysical). 20 s is adopted inside 10-50 s.
i_cut = find(u > 0, 1, "last") + 1;                      % first sample with duty 0 after the last on period
[~, i_peak] = max(Ts(i_cut:end));
lag_after_cut = (i_peak - 1) * dt;
tau_adopt = 20;
i_adopt = find(taus == tau_adopt);
p = P(i_adopt, :)';
K2 = p(1); Ktheta = p(2); K1 = p(3);

%% 3. Derived quantities and the MATLAB placeholder parameters for comparison
T_op = 93;
loss_eff = Ktheta + K1 * ((T_op + K)^4 - (T_amb + K)^4) / (T_op - T_amb);    % 1/s at the operating point
duty_hold = 100 * (Ktheta * (T_op - T_amb) + K1 * ((T_op + K)^4 - (T_amb + K)^4)) / K2;   % % to hold 93 C
p_matlab = [1.33; 15 * 0.01 / 25; 1.68e-11];            % K2, h*A/C_th, K1 from modelo_FrED.m
Tsim = replay(t, u, p, tau_adopt, T_amb, Tm(1));
Tsim_matlab = replay(t, u, p_matlab, 5, T_amb, Tm(1));
rmse_matlab = sqrt(mean((Tsim_matlab - Tm).^2));

fprintf("Experiment 1: %d samples, %.0f s, T_amb %.1f C, duty cut -> peak lag %.1f s\n", numel(t), t(end) - t(1), T_amb, lag_after_cut);
fprintf("\n  tau [s]   K2 [C/s]   Ktheta [1/s]   K1 [1/(K^3 s)]   replay RMSE [C]\n");
for k = 1:numel(taus)
    mark = "";
    if k == i_min, mark = "  <- min"; end
    if k == i_adopt, mark = mark + "  <- adopted"; end
    fprintf("  %5.0f    %7.3f    %10.5f     %10.3e      %6.2f%s\n", taus(k), P(k, 1), P(k, 2), P(k, 3), rmse(k), mark);
end
fprintf("\nAdopted tau = %g s:  K2 = %.3f C/s per unit duty,  Ktheta = %.5f 1/s,  K1 = %.3e 1/(K^3 s)\n", tau_adopt, K2, Ktheta, K1);
fprintf("Effective loss at %g C: %.4f 1/s;  duty to hold %g C: %.1f %%\n", T_op, loss_eff, T_op, duty_hold);
fprintf("Replay RMSE: identified %.2f C  vs  MATLAB placeholders %.1f C\n", rmse(i_adopt), rmse_matlab);
fprintf("tau is weakly identified: lower bound %.0f s (peak lag after the cut), upper bound ~50 s (Ktheta < 0 beyond).\n", lag_after_cut);
fprintf("Ktheta and K1 compensate each other below 120 C: only their combined loss at the operating point is reliable.\n");

%% 4. Save results
out = struct("experiment", "exp1_heater_openloop_25_40_0", "method", "least squares (A\b) of eq. 70 on smoothed dT/dt; tau by replay RMSE grid search", ...
    "T_amb_C", T_amb, "tau_s", tau_adopt, "tau_argmin_s", taus(i_min), "lag_after_duty_cut_s", lag_after_cut, ...
    "K2_C_per_s_per_unit_duty", K2, "hA_over_Cth_1_per_s", Ktheta, "K1_1_per_K3_s", K1, ...
    "effective_loss_coefficient_at_93C_1_per_s_secant", loss_eff, "duty_pct_to_hold_93C", duty_hold, ...
    "replay_rmse_C", rmse(i_adopt), "replay_rmse_matlab_placeholders_C", rmse_matlab, ...
    "grid", struct("tau_s", taus, "K2", P(:, 1)', "Ktheta", P(:, 2)', "K1", P(:, 3)', "rmse_C", rmse));
fid = fopen(fullfile(dataDir, "exp1_thermal_fit_matlab.json"), "w");
fwrite(fid, jsonencode(out, "PrettyPrint", true)); fclose(fid);

%% 5. Figure
fig = figure("Position", [100 100 1000 800], "Color", "w");
tiledlayout(3, 1);
nexttile; hold on; grid on;
yyaxis right; plot(t, 100 * u, "Color", [0 0.6 0.2], "HandleVisibility", "off", "Marker", "none", "LineStyle", "-"); ylabel("duty [%]"); ylim([0 100]);
yyaxis left;
plot(t, Tm, "k", "DisplayName", "measured (filtered)", "Marker", "none", "LineStyle", "-");
plot(t, Tsim, "Color", [0.82 0.54 0], "LineWidth", 1.5, "DisplayName", sprintf("eq. 70 identified, tau %g s (RMSE %.2f C)", tau_adopt, rmse(i_adopt)), "Marker", "none", "LineStyle", "-");
plot(t, Tsim_matlab, "Color", [0.5 0.5 0.5], "DisplayName", sprintf("MATLAB placeholders (RMSE %.0f C)", rmse_matlab), "Marker", "none", "LineStyle", "--");
ylabel("T [C]"); legend("Location", "best"); title("Experiment 1: heater open loop, replay with the recorded duty (green: duty)");
nexttile; hold on; grid on;
plot(taus, rmse, "o-"); plot(tau_adopt, rmse(i_adopt), "s", "MarkerSize", 10, "MarkerFaceColor", [0.82 0.54 0]);
xlabel("tau [s]"); ylabel("replay RMSE [C]"); title(sprintf("Delay search: shallow minimum; 20 s adopted (peak %.0f s after the duty cut, Ktheta < 0 above ~50 s)", lag_after_cut));
nexttile; hold on; grid on;
n = round(tau_adopt / dt); Td = [repmat(Ts(1), n, 1); Ts(1:end - n)];
A = [u, -(Td - T_amb), -((Td + K).^4 - (T_amb + K)^4)];
plot(t, dTdt, "k", "DisplayName", "dT/dt measured (smoothed)"); plot(t, A * p, "Color", [0.82 0.54 0], "DisplayName", "regression A*p");
xlabel("t [s]"); ylabel("dT/dt [C/s]"); legend("Location", "best"); title("Linear regression on the derivative");
exportgraphics(fig, fullfile(here, "identify_thermal.png"), "Resolution", 120);

%% ------------------------------------------------------------------------------------------------
function Tsim = replay(t, u, p, tau, T_amb, T0)
%REPLAY Euler integration of eq. 70 with the recorded duty; losses use T(t - tau).
dt = t(2) - t(1); n = round(tau / dt); N = numel(t); K = 273.15;
Tsim = zeros(N, 1); Tsim(1) = T0;
for i = 1:N - 1
    Td = Tsim(max(i - n, 1));
    dT = p(1) * u(i) - p(2) * (Td - T_amb) - p(3) * ((Td + K)^4 - (T_amb + K)^4);
    Tsim(i + 1) = Tsim(i) + dt * dT;
end
end
