clear; clc; close all;
here = fileparts(mfilename("fullpath"));
dataDir = fullfile(here, "..", "data");
opts = detectImportOptions(fullfile(dataDir, "retrieval", "session_20261005_181339.csv"), "VariableNamingRule", "preserve");
D = readtable(fullfile(dataDir, "retrieval", "session_20261005_181339.csv"), opts);
t   = D.t_s;
en  = D.dc_motor_open_loop_enabled == 1;
u   = D.dc_motor_open_loop_pwm_pct;
rpm = D.spooler_rpm_open_loop;

%% 1
cmd = u; cmd(~en) = NaN;
edges = [1; find(diff(cmd) ~= 0 | isnan(diff(cmd))) + 1; numel(t) + 1];
holds = struct("duty", {}, "i0", {}, "i1", {}, "rpm", {}, "rpm_std", {});
for k = 1:numel(edges) - 1
    i0 = edges(k); i1 = edges(k + 1) - 1;
    if isnan(cmd(i0)) || t(i1) - t(i0) < 10
        continue                                   % transient spinbox values (3, 5, 6 %) last < 1 s
    end
    tail = round(i0 + 0.5 * (i1 - i0)):i1;         % plateau = last 50 % of the hold
    r = rpm(tail); r = r(~isnan(r));
    holds(end + 1) = struct("duty", cmd(i0), "i0", i0, "i1", i1, "rpm", mean(r), "rpm_std", std(r)); %#ok<SAGROW>
end
duty = [holds.duty]'; rpm_ss = [holds.rpm]';

%% 2
on = duty > 0;
c = polyfit(duty(on), rpm_ss(on), 1);              % [K, rpm0]
K_rpm = c(1); rpm0 = c(2);
rpm_fit = polyval(c, duty(on));
fprintf("Plateaus (duty %% -> rpm, std):\n");
fprintf("  %5.1f -> %6.2f  (%.2f)\n", [duty, rpm_ss, [holds.rpm_std]']');
fprintf("Static: rpm = %.3f * duty + %.2f   (max residual %.2f rpm)\n", K_rpm, rpm0, max(abs(rpm_fit - rpm_ss(on))));
fprintf("The line does not pass through zero: the motor jumps to ~%.0f rpm as soon as it moves; the dead zone\n", rpm0);
fprintf("(duty below which it does not turn, ~15 %%) was not swept in this run and is kept as an estimate.\n");

%% 3
taus = 0.05:0.01:3;
steps = struct("name", {}, "tau", {}, "a", {}, "b", {});
for k = 2:numel(holds)
    a = holds(k - 1).rpm; b = holds(k).rpm;
    i0 = holds(k).i0; t0 = t(i0);
    win = i0:min(i0 + round(8 / 0.1), holds(k).i1);
    tw = t(win) - t0; rw = rpm(win); ok = ~isnan(rw);
    err = arrayfun(@(tau) sum((b + (a - b) * exp(-tw(ok) / tau) - rw(ok)).^2), taus);
    [~, j] = min(err);
    steps(end + 1) = struct("name", sprintf("%g->%g", holds(k - 1).duty, holds(k).duty), "tau", taus(j), "a", a, "b", b); %#ok<SAGROW>
end
fprintf("\nTime constant per step [s]:\n");
for k = 1:numel(steps)
    fprintf("  %-8s %.2f\n", steps(k).name, steps(k).tau);
end
tau_med = median([steps.tau]);
fprintf("Median %.2f s; the twin uses 0.4 s (the clean steps 65->80 and 80->0 give 0.3-0.5 s; the others are\n", tau_med);
fprintf("stretched by encoder noise at low speed).\n");

%% 4. 
duty_cl = [16.7 33.2 68.8]; rpm_cl = [20 30 45];
fprintf("\nClosed-loop steady points (exp2) vs line: residuals %s rpm\n", mat2str(round(rpm_cl - polyval(c, duty_cl), 2)));

%% 5. 
out = struct("experiment", "exp2b_dc_motor_openloop", "source", "retrieval/session_20261005_181339.csv", ...
    "method", "plateau means (last 50 % of each hold), polyfit degree 1, tau by grid search of a first-order step fit", ...
    "plateaus", struct("duty_pct", duty, "rpm", rpm_ss, "rpm_std", [holds.rpm_std]'), ...
    "rpm_per_duty_pct", K_rpm, "rpm_intercept", rpm0, "tau_s_per_step", cell2struct({steps.tau}, cellstr(matlab.lang.makeValidName([steps.name])), 2), ...
    "tau_s_median", tau_med, "tau_s_adopted", 0.4, "dead_zone_duty_pct_estimate", 15);
fid = fopen(fullfile(dataDir, "exp2b_motor_fit_matlab.json"), "w");
fwrite(fid, jsonencode(out, "PrettyPrint", true)); fclose(fid);

%% 6.
fig = figure("Position", [100 100 1000 700], "Color", "w");
tiledlayout(2, 1);
nexttile; hold on; grid on;
yyaxis right; plot(t, cmd, "Color", [0 0.6 0.2], "HandleVisibility", "off", "Marker", "none", "LineStyle", "-"); ylabel("duty [%]"); ylim([0 100]);
yyaxis left;
plot(t, rpm, "Color", [0.3 0.5 0.9], "DisplayName", "encoder rpm", "Marker", ".", "LineStyle", "none");
for k = 1:numel(holds)
    plot(t([holds(k).i0 holds(k).i1]), holds(k).rpm * [1 1], "r", "LineWidth", 2, "HandleVisibility", "off", "Marker", "none", "LineStyle", "-");
end
plot(NaN, NaN, "r", "LineWidth", 2, "DisplayName", "plateau mean", "Marker", "none", "LineStyle", "-");
for k = 1:numel(steps)
    i0 = holds(k + 1).i0; tt = t(i0):0.05:t(i0) + 8;
    plot(tt, steps(k).b + (steps(k).a - steps(k).b) * exp(-(tt - t(i0)) / steps(k).tau), "Color", [0.82 0.54 0], "LineWidth", 1.5, "HandleVisibility", "off", "Marker", "none", "LineStyle", "-");
end
plot(NaN, NaN, "Color", [0.82 0.54 0], "LineWidth", 1.5, "DisplayName", "first-order fit (tau per step)", "Marker", "none", "LineStyle", "-");
ylabel("rpm"); xlabel("t [s]"); legend("Location", "best"); title("Spooler open loop: 20 / 35 / 50 / 65 / 80 / 0 % (green: duty)");
nexttile; hold on; grid on;
errorbar(duty(on), rpm_ss(on), [holds(on).rpm_std]', "o", "DisplayName", "open-loop plateaus");
plot(duty_cl, rpm_cl, "s", "MarkerSize", 9, "DisplayName", "closed-loop steady points (exp2)");
xx = 0:100; plot(xx, polyval(c, xx), "Color", [0.82 0.54 0], "LineWidth", 1.5, "DisplayName", sprintf("rpm = %.3f duty + %.1f", K_rpm, rpm0));
xlabel("duty [%]"); ylabel("rpm"); legend("Location", "best"); title("Static curve (unloaded)");
exportgraphics(fig, fullfile(here, "identify_motor.png"), "Resolution", 120);
