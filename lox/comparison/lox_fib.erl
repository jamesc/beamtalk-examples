%% Copyright 2026 James Casey
%% SPDX-License-Identifier: Apache-2.0
%%
%% What the two Lox interpreters need for the book's `fib` benchmark, in plain
%% Erlang and with the same design: an object is a map with its class, a
%% variable that changes is in the process dictionary, and the virtual machine
%% runs the bytecode that `Compiler` makes. What `fib` does not use is there
%% where a choice has to be made between more things, and is an `error(unused)`
%% where it would be more than a line.

-module(lox_fib).
-export([walker/1, vm/1, main/0]).

now_s(F) -> T = erlang:monotonic_time(), V = F(),
    {V, erlang:convert_time_unit(erlang:monotonic_time() - T, native,
        microsecond) / 1.0e6}.

main() ->
    N = 35.0,
    {F, Tf} = now_s(fun() -> fib(N) end),
    {W, Tw} = now_s(fun() -> walker(N) end),
    {V, Tv} = now_s(fun() -> vm(N) end),
    9227465.0 = F, F = W, F = V,
    io:format("no interpreter ~.2f~ntree-walker ~.2f~nvirtual machine ~.2f~n", [Tf, Tw,
        Tv]).

%% fib without an interpreter, to compare.
fib(N) when N < 2.0 -> N;
fib(N) -> fib(N - 2.0) + fib(N - 1.0).

error_at(Line, Message) -> error({lox, Line, Message}).

%% === cells ===
cell_get_or(#{class := 'Cell', key := K}, F) -> case get(K) of undefined -> F(); V ->
    V end.
cell_get(#{class := 'Cell', key := K}) -> get(K).

%% === operators ===
is_true(B) when is_boolean(B) -> B; is_true(nil) -> false; is_true(_) -> true.
add(L, R, Line) -> case {L, R} of
    {A, B} when is_float(A), is_float(B) -> try A + B catch error:_ -> infinity end;
    {A, B} when is_binary(A), is_binary(B) -> <<A/binary, B/binary>>;
    _ -> error_at(Line, "Operands must be two numbers or two strings.") end.
subtract(L, R, Line) -> case {L, R} of
    {A, B} when is_float(A), is_float(B) -> try A - B catch error:_ -> infinity end;
    _ -> error_at(Line, "Operands must be numbers.") end.
less(L, R, Line) -> case {L, R} of
    {A, B} when is_float(A), is_float(B) -> A < B;
    _ -> error_at(Line, "Operands must be numbers.") end.

%% === the tree ===
tok(Type, Lexeme, Line) -> #{class => 'Token', type => Type, lexeme => Lexeme,
    literal => nil, line => Line}.
tree() ->
    N = #{class => 'Local', name => tok(identifier, <<"n">>, 2), index => 0},
    Lit = fun(X) -> #{class => 'Literal', value => X, token => tok(number, <<"2">>,
        2)} end,
    Fib = #{class => 'Global', name => tok(identifier, <<"fib">>, 3),
        cell => fibcell()},
    Call = fun(X) -> #{class => 'Call', callee => Fib, paren => tok(right_paren,
        <<")">>, 3), arguments => [#{class => 'Binary', left => N,
        operator => tok(minus, <<"-">>, 3), right => Lit(X)}]} end,
    [#{class => 'If', condition => #{class => 'Binary', left => N,
        operator => tok(less, <<"<">>, 2), right => Lit(2.0)},
        then => #{class => 'Return', value => N, keyword => tok(return, <<"return">>,
        2)}, 'else' => nil, keyword => tok('if', <<"if">>, 2)},
     #{class => 'Return', value => #{class => 'Binary', left => Call(2.0),
         operator => tok(plus, <<"+">>, 3), right => Call(1.0)}, keyword => tok(return,
         <<"return">>, 3)}].
fibcell() -> #{class => 'Cell', key => {global, <<"fib">>}}.

%% === the tree-walker ===
walker(N) ->
    Code = #{class => 'FunctionExpr', name => tok(identifier, <<"fib">>, 1),
        kind => function, parameters => [fixed], body => tree()},
    put({global, <<"fib">>}, #{class => 'Function', code => Code, environment => [],
        identity => make_ref()}),
    evaluate(#{class => 'Interp', print => fun(X) -> X end, depth => 0},
        #{class => 'Call', callee => #{class => 'Global', name => tok(identifier,
            <<"fib">>, 7), cell => fibcell()}, paren => tok(right_paren, <<")">>, 7),
            arguments => [#{class => 'Literal', value => N, token => tok(number,
            <<"35">>, 7)}]}, []).

execute_all(_, [], _) -> done;
execute_all(I, [#{class := 'DefineLocal', value := V, storage := fixed,
    recursive := false} | Rest], Env) ->
    execute_all(I, Rest, [evaluate(I, V, Env) | Env]);
execute_all(I, [S | Rest], Env) ->
    case execute(I, S, Env) of done -> execute_all(I, Rest, Env); Returned ->
        Returned end.

execute(I, #{class := 'Expression', expression := E}, Env) -> evaluate(I, E, Env), done;
execute(I, #{class := 'Return', value := nil}, _) -> _ = I, #{class => 'Returned',
    value => nil};
execute(I, #{class := 'Return', value := E}, Env) -> #{class => 'Returned',
    value => evaluate(I, E, Env)};
execute(I, #{class := 'If', condition := C, then := T, 'else' := E}, Env) ->
    case is_true(evaluate(I, C, Env)) of
        true -> execute(I, T, Env);
        false -> case E of nil -> done; _ -> execute(I, E, Env) end
    end;
execute(I, #{class := 'Block', statements := S}, Env) -> execute_all(I, S, Env);
execute(I, #{class := 'While', condition := C, body := B} = S, Env) ->
    case is_true(evaluate(I, C, Env)) of
        true -> case execute(I, B, Env) of done -> execute(I, S, Env); R -> R end;
        false -> done
    end;
execute(I, #{class := 'Print', expression := E}, Env) -> io:format("~p~n", [evaluate(I,
    E, Env)]), done;
execute(I, #{class := 'DefineGlobal', cell := #{class := 'Cell', key := K},
    value := E}, Env) -> put(K, evaluate(I, E, Env)), done.

evaluate(I, #{class := 'Local', index := N}, Env) -> _ = I, local(N, Env);
evaluate(_, #{class := 'Literal', value := V}, _) -> V;
evaluate(I, #{class := 'Binary', left := L, operator := Op, right := R}, Env) ->
    apply_op(Op, evaluate(I, L, Env), evaluate(I, R, Env));
evaluate(I, #{class := 'Call', callee := Callee} = E, Env) ->
    case Callee of
        #{class := 'Get'} -> error(unused);
        _ -> call(I, evaluate(I, Callee, Env), E, Env)
    end;
evaluate(_, #{class := 'Global', cell := C, name := Name}, _) -> cell_get_or(C,
    fun() -> undefined_variable(Name) end);
evaluate(I, #{class := 'Get', object := O}, Env) -> evaluate(I, O, Env), error(unused);
evaluate(I, #{class := 'SetLocal', value := V}, Env) -> evaluate(I, V, Env),
    error(unused);
evaluate(I, #{class := 'Set', value := V}, Env) -> evaluate(I, V, Env), error(unused);
evaluate(I, #{class := 'Logical', left := L, operator := #{class := 'Token',
    type := T}, right := R}, Env) ->
    V = evaluate(I, L, Env), case is_true(V) =:= (T =:= 'or') of true -> V; false ->
        evaluate(I, R, Env) end;
evaluate(I, #{class := 'Unary', operator := #{class := 'Token', type := bang},
    right := R}, Env) -> not is_true(evaluate(I, R, Env));
evaluate(I, #{class := 'SetGlobal', cell := #{class := 'Cell', key := K}, value := E},
    Env) -> V = evaluate(I, E, Env), put(K, V), V;
evaluate(_, #{class := 'FunctionExpr'} = C, Env) -> #{class => 'Function', code => C,
    environment => Env, identity => make_ref()};
evaluate(_, #{class := 'SuperMethod'}, _) -> error(unused);
evaluate(_, #{class := 'ClassExpr'}, _) -> error(unused);
evaluate(I, #{class := 'Grouping', expression := E}, Env) -> evaluate(I, E, Env).

undefined_variable(#{class := 'Token', lexeme := L, line := Line}) -> error_at(Line,
    ["Undefined variable '", L, "'."]).

local(N, Env) -> case at(N, Env) of #{class := 'Cell'} = C -> cell_get(C); V -> V end.
at(0, [V | _]) -> V;
at(N, [_ | Rest]) -> at(N - 1, Rest).

apply_op(#{class := 'Token', type := T, line := Line}, L, R) ->
    case T of
        plus -> add(L, R, Line);
        minus -> subtract(L, R, Line);
        star -> L * R; slash -> L / R;
        less -> less(L, R, Line);
        less_equal -> L =< R; greater -> less(R, L, Line); greater_equal -> R =< L;
        equal_equal -> L == R; bang_equal -> L /= R
    end.

call(I, Callee, #{class := 'Call', arguments := Args, paren := Paren}, Env) ->
    case Callee of
        #{class := 'Function', code := Code, environment := Outer} -> run_function(I,
            Code, Args, Outer, Env, Paren);
        #{class := 'Class'} -> error(unused);
        #{class := 'Bound'} -> error(unused);
        #{class := 'Native'} -> error(unused);
        _ -> error(not_callable)
    end.

run_function(I, #{class := 'FunctionExpr', parameters := Ps, body := Body,
    kind := Kind}, Args, Outer, Env, Paren) ->
    Frame = push(I, Args, Outer, Env),
    check(length(Args), length(Ps), Paren),
    Inside = case lists:any(fun(P) -> P =/= fixed end, Ps) of true -> error(unused);
        false -> Frame end,
    Completion = execute_all(deeper(I, Paren), Body, Inside),
    case Kind of
        initializer -> local(0, Outer);
        _ -> case Completion of #{class := 'Returned', value := V} -> V; _ -> nil end
    end.

deeper(#{class := 'Interp', depth := 10000}, #{class := 'Token', line := Line}) ->
    error_at(Line, "Stack overflow.");
deeper(#{class := 'Interp', print := P, depth := D}, _) -> #{class => 'Interp',
    print => P, depth => D + 1}.

push(_, [], Outer, _) -> Outer;
push(I, [A | Rest], Outer, Env) -> push(I, Rest, [evaluate(I, A, Env) | Outer], Env).

check(N, N, _) -> true;
check(_, _, #{class := 'Token', line := Line}) -> error_at(Line,
    "Wrong number of arguments.").

%% === the virtual machine ===
code(Is) -> << <<Op, A, B:16>> || {Op, A, B} <- Is >>.

vm(N) ->
    Fib = #{class => 'Chunk', name => <<"fib">>, arity => 1, constants => {2.0,
        fibcell(), 2.0, fibcell(), 1.0},
        code => code([{$l,0,0},{$k,0,2},{$<,0,2},{$?,0,3},{$l,0,0},{$r,0,0},{$j,0,0},{$g,1,3},{$l,0,1},{$k,2,3},{$-,0,3},{$c,1,3},
                     {$g,3,3},{$l,0,2},{$k,4,3},{$-,0,3},{$c,1,3},{$+,0,3},{$r,0,0},{$n,0,0},{$r,0,0}])},
    put({global, <<"fib">>}, #{class => 'Closure', chunk => Fib, captured => {},
        identity => make_ref()}),
    Main = #{class => 'Chunk', name => <<"script">>, arity => 0,
        constants => {fibcell(), N},
        code => code([{$g,0,7},{$k,1,7},{$c,1,7},{$r,0,0}])},
    run(code_of(Main), [nil], #{class => 'Frame', chunk => Main, captured => {},
        depth => 0}).
code_of(#{class := 'Chunk', code := C}) -> C.

run(<<Op, A, B:16, Rest/binary>>, Stack, Frame) ->
    case Op of
        $j -> run(skip(B, Rest), Stack, Frame);
        $? -> case is_true(hd(Stack)) of true -> run(Rest, tl(Stack), Frame); false ->
            run(skip(B, Rest), tl(Stack), Frame) end;
        $& -> case is_true(hd(Stack)) of true -> run(Rest, tl(Stack), Frame); false ->
            run(skip(B, Rest), Stack, Frame) end;
        $| -> case is_true(hd(Stack)) of true -> run(skip(B, Rest), Stack, Frame);
            false -> run(Rest, tl(Stack), Frame) end;
        $r -> hd(Stack);
        _ -> run(Rest, perform(Op, A, B, Stack, Frame), Frame)
    end.

skip(N, Code) -> Size = N * 4, <<_:Size/binary, Rest/binary>> = Code, Rest.

constant(A, #{class := 'Frame', chunk := #{class := 'Chunk', constants := Cs}}) ->
    element(A + 1, Cs).

perform(Op, A, B, Stack, Frame) ->
    case Op of
        $k -> [constant(A, Frame) | Stack];
        $n -> [nil | Stack];
        $t -> [true | Stack];
        $f -> [false | Stack];
        $. -> tl(Stack);
        $D -> drop(B, Stack);
        $x -> [hd(Stack) | tl(tl(Stack))];
        $l -> [at(B, Stack) | Stack];
        $L -> [cell_get(at(B, Stack)) | Stack];
        $g -> C = constant(A, Frame), [cell_get_or(C, fun() -> error_at(B,
            "Undefined variable.") end) | Stack];
        $d -> #{class := 'Cell', key := K} = constant(A, Frame), put(K, hd(Stack)),
            tl(Stack);
        $+ -> [R, L | Below] = Stack, [add(L, R, B) | Below];
        $- -> [R, L | Below] = Stack, [subtract(L, R, B) | Below];
        $* -> [R, L | Below] = Stack, [L * R | Below];
        $/ -> [R, L | Below] = Stack, [L / R | Below];
        $< -> [R, L | Below] = Stack, [less(L, R, B) | Below];
        $> -> [R, L | Below] = Stack, [less(R, L, B) | Below];
        $= -> [R, L | Below] = Stack, [L == R | Below];
        $! -> [not is_true(hd(Stack)) | tl(Stack)];
        $c -> vm_call(A, Stack, B, Frame);
        $P -> io:format("~p~n", [hd(Stack)]), tl(Stack)
    end.

drop(0, Stack) -> Stack;
drop(N, [_ | Rest]) -> drop(N - 1, Rest).

vm_call(Count, Stack, Line, Frame) ->
    case at(Count, Stack) of
        #{class := 'Closure'} = F -> enter(F, Count, Stack, Line, Frame);
        #{class := 'Bound'} -> error(unused);
        #{class := 'Class'} -> error(unused);
        #{class := 'Native'} -> error(unused);
        _ -> error_at(Line, "Can only call functions and classes.")
    end.

enter(#{class := 'Closure', chunk := #{class := 'Chunk', arity := Arity,
    code := Code} = Chunk, captured := Captured}, Count, Stack, Line,
    #{class := 'Frame', depth := D}) ->
    case Count =:= Arity of true -> ok; false -> error_at(Line,
        "Wrong number of arguments.") end,
    case D of 10000 -> error_at(Line, "Stack overflow."); _ -> ok end,
    Result = run(Code, Stack, #{class => 'Frame', chunk => Chunk, captured => Captured,
        depth => D + 1}),
    [Result | drop(Count + 1, Stack)].
