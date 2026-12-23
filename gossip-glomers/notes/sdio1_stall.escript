#!/usr/bin/env escript
%% Copyright 2026 James Casey
%% SPDX-License-Identifier: Apache-2.0
%%
%% `+SDio 1` can stall standard I/O: plain Erlang, no Beamtalk (seen on OTP 28).
%% The child has one process looping on io:get_line and another on io:put_chars;
%% the parent sends a line, waits for its echo, and sends the next. Run as
%% `./sdio1_stall.escript "+SDio 1"` (stalls) or with "" (gets all 20000 back).
-mode(compile).

-define(LINES, 20000).

main(["child"]) ->
    Writer = self(),
    spawn_link(fun() -> read(Writer) end),
    write();
main([Flags]) ->
    Port = open_port({spawn_executable, os:find_executable("escript")},
                     [{args, [escript:script_name(), "child"]},
                      {env, [{"ERL_FLAGS", Flags}]},
                      {line, 200}, binary]),
    drive(Port, 1).

read(Writer) ->
    case io:get_line("") of
        eof -> Writer ! eof;
        Line -> Writer ! {line, Line}, read(Writer)
    end.

write() ->
    receive
        {line, Line} -> io:put_chars(Line), write();
        eof -> ok
    end.

drive(_Port, N) when N > ?LINES ->
    io:format("all ~b lines echoed~n", [?LINES]);
drive(Port, N) ->
    port_command(Port, [binary:copy(<<"x">>, 80), $\n]),
    receive
        {Port, {data, _}} -> drive(Port, N + 1)
    after 5000 ->
        io:format("STALLED after ~b lines~n", [N - 1]),
        {os_pid, Child} = erlang:port_info(Port, os_pid),
        os:cmd("kill -9 " ++ integer_to_list(Child)),
        halt(1)
    end.
