function S = read_fred_sections(path)

lines = readlines(path);
heads = find(endsWith(strtrim(lines), " DATA"));
S = struct();
for k = 1:numel(heads)
    first = heads(k);
    if k < numel(heads)
        last = heads(k + 1) - 1;
    else
        last = numel(lines);
    end
    block = lines(first + 1:last);
    block = block(strlength(strtrim(block)) > 0);
    if numel(block) < 2            % header only: the section is empty
        continue
    end
    header = strtrim(split(block(1), ","))';
    cells = split(block(2:end), ",");
    if numel(block) == 2           % a single data row comes back as a column vector
        cells = reshape(cells, 1, []);
    end
    values = str2double(cells);
    T = array2table(values, "VariableNames", matlab.lang.makeValidName(header));
    T.Properties.VariableDescriptions = header;
    key = lower(strtrim(erase(lines(first), " DATA")));   % temperature, extruder motor, cooling, ...
    key = strrep(key, " motor", "");
    S.(key) = T;
end
end
