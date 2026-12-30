import { expectTypeOf, test } from 'vitest';

import type { components, operations } from './generated/schema';

type Schemas = components['schemas'];
type Identity = Schemas['Identity'];
type Writes = 'createUser' | 'updateUser' | 'resetUserPassword';
type Body<T extends Writes> =
  operations[T]['requestBody']['content']['application/json'];

test('login and session confirmation require the same change-only state', () => {
  type Login =
    operations['login']['responses'][200]['content']['application/json'];
  type Current =
    operations['getCurrentUser']['responses'][200]['content']['application/json'];
  expectTypeOf<Login>().toEqualTypeOf<Identity>();
  expectTypeOf<Current>().toEqualTypeOf<Identity>();
  expectTypeOf<Identity>().toExtend<{ must_change_password: boolean }>();
  expectTypeOf<Identity['user']>().not.toHaveProperty('edit_token');
});

test('page and detail have distinct projections for management', () => {
  type List =
    operations['listUsers']['responses'][200]['content']['application/json'];
  type Read =
    operations['getUser']['responses'][200]['content']['application/json'];
  expectTypeOf<List['items'][number]>().toEqualTypeOf<Schemas['UserRow']>();
  expectTypeOf<List['items'][number]>().not.toHaveProperty('edit_token');
  expectTypeOf<Read>().toEqualTypeOf<Schemas['UserDetail']>();
  expectTypeOf<Read['edit_token']>().toEqualTypeOf<string>();
  expectTypeOf<Read>().not.toHaveProperty('auth_version');
  expectTypeOf<Read>().not.toHaveProperty('temporary_password');
});

test('write types retain PATCH alternatives and explicit confirmations', () => {
  type Patch = Body<'updateUser'>;
  type Enable = Extract<Patch, { is_active: true }>;
  type Disable = Extract<Patch, { is_active: false }>;
  expectTypeOf<
    Body<'createUser'>['initial_password']
  >().toEqualTypeOf<string>();
  expectTypeOf<Patch['edit_token']>().toEqualTypeOf<string>();
  expectTypeOf<Enable['temporary_password']>().toEqualTypeOf<string>();
  expectTypeOf<Enable['confirm_last_temporary']>().toEqualTypeOf<
    true | undefined
  >();
  expectTypeOf<Disable>().not.toHaveProperty('temporary_password');
  expectTypeOf<Disable['confirm_terminal']>().toEqualTypeOf<true | undefined>();
  expectTypeOf<Body<'resetUserPassword'>>().toExtend<{
    edit_token: string;
    temporary_password: string;
  }>();
  expectTypeOf<
    operations['updateUser']['responses'][409]['content']['application/json']
  >().toEqualTypeOf<Schemas['ErrorBody']>();
});
